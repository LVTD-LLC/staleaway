import base64
import threading
import time as time_module
from datetime import time

from allauth.account.models import EmailAddress
from allauth.account.utils import send_email_confirmation
from allauth.account.views import SignupView
from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.core.cache import cache
from django.db.models import Count, Q
from django.http import Http404, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.views.generic import DetailView, FormView, ListView, TemplateView, UpdateView
from django_q.tasks import async_task

from core import billing, freshness, freshness_llm, waitlist
from core.audit_workbook import COLUMNS as AUDIT_COLUMNS
from core.audit_workbook import EXAMPLE_ROWS as AUDIT_EXAMPLE_ROWS
from core.audit_workbook import build_audit_workbook
from core.blog_publishing import is_repository_post
from core.choices import BlogPostStatus, FindingStatus, WaitlistStatus
from core.features import stale_detection_enabled
from core.forms import ProfileUpdateForm, SitemapForm, SitemapSettingsForm, WaitlistForm
from core.models import (
    ApiToken,
    BlogPost,
    Feedback,
    Finding,
    OAuthGrant,
    Page,
    Profile,
    Sitemap,
    WaitlistEntry,
)
from core.page_dates import check_page_dates, page_dates_outcome
from core.sitemap_finder import FinderInputError, FinderResult, find_sitemaps
from core.sitemap_inventory import build_inventory, inventory_outcome, sitemap_address
from core.text_search import MAX_PHRASE_INPUT, search_site, text_search_outcome
from staleaway.utils import get_staleaway_logger

logger = get_staleaway_logger(__name__)


class LandingPageView(TemplateView):
    template_name = "pages/landing-page.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["content_review_guide"] = BlogPost.objects.filter(
            slug="website-content-review-checklist", status=BlogPostStatus.PUBLISHED
        ).first()
        context["sitemap_guide"] = BlogPost.objects.filter(
            slug="find-your-website-sitemap", status=BlogPostStatus.PUBLISHED
        ).first()
        context["review_monitoring_guide"] = BlogPost.objects.filter(
            slug="content-review-vs-change-monitoring", status=BlogPostStatus.PUBLISHED
        ).first()
        context["outdated_content_guide"] = BlogPost.objects.filter(
            slug="find-outdated-website-content", status=BlogPostStatus.PUBLISHED
        ).first()
        return context


class ToolsView(TemplateView):
    template_name = "tools/index.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["review_monitoring_guide"] = BlogPost.objects.filter(
            slug="content-review-vs-change-monitoring", status=BlogPostStatus.PUBLISHED
        ).first()
        return context


class NonprofitsView(TemplateView):
    template_name = "pages/for_nonprofits.html"


class DocumentationView(TemplateView):
    template_name = "pages/for_documentation.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        for key, slug in {
            "content_review_guide": "website-content-review-checklist",
            "sitemap_guide": "find-your-website-sitemap",
            "outdated_content_guide": "find-outdated-website-content",
        }.items():
            context[key] = BlogPost.objects.filter(
                slug=slug, status=BlogPostStatus.PUBLISHED
            ).first()
        return context


class WordPressView(DocumentationView):
    template_name = "pages/for_wordpress.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["updated_date_guide"] = BlogPost.objects.filter(
            slug="wordpress-last-updated-date", status=BlogPostStatus.PUBLISHED
        ).first()
        return context


class ContentReviewPlannerView(TemplateView):
    template_name = "tools/review_planner.html"
    extra_context = {
        "planner_fields": [
            {
                "key": "pages",
                "label": "Pages to review",
                "example": "60",
                "hint": "1–100,000 pages. Choose a distinct, manageable review list.",
            },
            {
                "key": "minutesPerPage",
                "label": "Minutes per page",
                "example": "8",
                "hint": "1–480 minutes. Estimate a careful review, not just opening a link.",
            },
            {
                "key": "sessionMinutes",
                "label": "Minutes per session",
                "example": "30",
                "hint": "1–480 minutes reserved for each review session.",
            },
            {
                "key": "sessionsPerWeek",
                "label": "Sessions per week",
                "example": "2",
                "hint": "1–7 sessions. This planner does not assign sessions to days.",
            },
            {
                "key": "targetWeeks",
                "label": "Target weeks",
                "example": "8",
                "hint": "1–104 weeks. A planning window, not a promised deadline.",
            },
        ],
    }

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["review_monitoring_guide"] = BlogPost.objects.filter(
            slug="content-review-vs-change-monitoring", status=BlogPostStatus.PUBLISHED
        ).first()
        context["content_review_guide"] = BlogPost.objects.filter(
            slug="website-content-review-checklist", status=BlogPostStatus.PUBLISHED
        ).first()
        return context


SITEMAP_FINDER_CLIENT_LIMIT = 12
SITEMAP_FINDER_GLOBAL_LIMIT = 300
SITEMAP_FINDER_WINDOW_SECONDS = 600
_sitemap_finder_global = {"window": 0, "count": 0}
_sitemap_finder_lock = threading.Lock()
# Each lookup can hold a gunicorn thread for the whole budget. One slot per worker
# process (3 workers x 2 threads in production) keeps at least half the threads free.
_sitemap_finder_slots = threading.BoundedSemaphore(1)


def _sitemap_finder_client(request) -> str:
    """Use the address appended by the reverse proxy, not a visitor-supplied entry.

    Assumes exactly one trusted proxy (CapRover nginx) in front of the app. Revisit
    if a CDN or second proxy is added, or every visitor will share one key.
    """
    forwarded = [part.strip() for part in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if part.strip()]
    return forwarded[-1] if forwarded else request.META.get("REMOTE_ADDR", "unknown")


def _sitemap_finder_allowed(request) -> bool:
    """Bound outbound lookups per client and per process without storing inputs."""
    window = int(time_module.time() // SITEMAP_FINDER_WINDOW_SECONDS)
    with _sitemap_finder_lock:
        if _sitemap_finder_global["window"] != window:
            _sitemap_finder_global.update(window=window, count=0)
        if _sitemap_finder_global["count"] >= SITEMAP_FINDER_GLOBAL_LIMIT:
            return False
        key = f"sitemap-finder:client:{window}:{_sitemap_finder_client(request)}"
        cache.add(key, 0, SITEMAP_FINDER_WINDOW_SECONDS)
        try:
            count = cache.incr(key)
        except ValueError:
            cache.set(key, 1, SITEMAP_FINDER_WINDOW_SECONDS)
            count = 1
        if count > SITEMAP_FINDER_CLIENT_LIMIT:
            return False
        _sitemap_finder_global["count"] += 1
    return True


# Fixed outcome classes for aggregate tool measurement. Never add the domain,
# sitemap addresses, response details or counts derived from the checked site.
# Redirects are not followed, so a sitemap may still exist at the destination.
_FINDER_CONCLUSIVE_OUTCOMES = {"urlset", "index", "missing", "not_sitemap"}


def sitemap_finder_outcome(result) -> str:
    """Classify a lookup as found, not_found or incomplete without site details."""
    if not isinstance(result, FinderResult):
        # Optional measurement must never break the finder page.
        return "incomplete"
    if result.found_anything:
        return "found"
    if (
        result.budget_exhausted
        or result.robots_outcome not in {"found", "missing"}
        or any(probe.outcome not in _FINDER_CONCLUSIVE_OUTCOMES for probe in result.probes)
    ):
        return "incomplete"
    return "not_found"


class SitemapFinderView(TemplateView):
    template_name = "tools/sitemap_finder.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["sitemap_guide"] = BlogPost.objects.filter(
            slug="find-your-website-sitemap", status=BlogPostStatus.PUBLISHED
        ).first()
        return context

    def post(self, request, *args, **kwargs):
        context = self.get_context_data(**kwargs)
        raw = request.POST.get("site", "")[:300]
        context["submitted"] = raw
        context["finder_outcome"] = "unavailable"
        if not settings.SITEMAP_FINDER_ENABLED:
            context["finder_error"] = "The sitemap finder is paused right now. Try again later."
            return self.render_to_response(context, status=503)
        if not _sitemap_finder_slots.acquire(blocking=False):
            context["finder_error"] = "The sitemap finder is busy. Try again in a minute."
            return self.render_to_response(context, status=429)
        try:
            if not _sitemap_finder_allowed(request):
                context["finder_error"] = "Too many lookups from this connection. Wait ten minutes and try again."
                return self.render_to_response(context, status=429)
            try:
                context["finder_result"] = find_sitemaps(raw)
                context["finder_outcome"] = sitemap_finder_outcome(context["finder_result"])
            except FinderInputError as error:
                context["finder_error"] = str(error)
                context["finder_outcome"] = "input_error"
            return self.render_to_response(context)
        finally:
            _sitemap_finder_slots.release()


class ContentInventoryView(TemplateView):
    """Build a page list from one public sitemap. Shares the finder's limits and kill switch."""

    template_name = "tools/content_inventory.html"
    preview_rows = 100

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["sitemap_guide"] = BlogPost.objects.filter(
            slug="find-your-website-sitemap", status=BlogPostStatus.PUBLISHED
        ).first()
        context["content_review_guide"] = BlogPost.objects.filter(
            slug="website-content-review-checklist", status=BlogPostStatus.PUBLISHED
        ).first()
        context["outdated_content_guide"] = BlogPost.objects.filter(
            slug="find-outdated-website-content", status=BlogPostStatus.PUBLISHED
        ).first()
        context["lastmod_guide"] = BlogPost.objects.filter(
            slug="sitemap-lastmod", status=BlogPostStatus.PUBLISHED
        ).first()
        return context

    def post(self, request, *args, **kwargs):
        context = self.get_context_data(**kwargs)
        raw = request.POST.get("sitemap", "")[:2100]
        context["submitted"] = raw
        context["inventory_outcome"] = "unavailable"
        if not settings.SITEMAP_FINDER_ENABLED:
            context["inventory_error"] = "The content inventory tool is paused right now. Try again later."
            return self.render_to_response(context, status=503)
        if not _sitemap_finder_slots.acquire(blocking=False):
            context["inventory_error"] = "The tool is busy. Try again in a minute."
            return self.render_to_response(context, status=429)
        try:
            if not _sitemap_finder_allowed(request):
                context["inventory_error"] = "Too many lookups from this connection. Wait ten minutes and try again."
                return self.render_to_response(context, status=429)
            try:
                address, other_sitemaps = sitemap_address(raw)
                result = build_inventory(address)
            except FinderInputError as error:
                context["inventory_error"] = str(error)
                context["inventory_outcome"] = "input_error"
                return self.render_to_response(context)
            context["inventory_outcome"] = inventory_outcome(result)
            context["inventory_result"] = result
            context["inventory_counts"] = result.age_counts()
            rows = result.sorted_entries()
            context["inventory_rows"] = rows[: self.preview_rows]
            context["inventory_more_rows"] = max(0, len(rows) - self.preview_rows)
            context["inventory_csv"] = result.to_csv() if rows else ""
            if rows:
                workbook = build_audit_workbook((entry.url, entry.lastmod_date) for entry in rows)
                context["inventory_workbook"] = base64.b64encode(workbook).decode("ascii")
            opened = {item.url for item in result.files}
            context["inventory_other_sitemaps"] = [url for url in other_sitemaps if url not in opened][:10]
            return self.render_to_response(context)
        finally:
            _sitemap_finder_slots.release()


class ContentAuditTemplateView(TemplateView):
    """The template page. Its form posts to the content inventory tool, which fills the workbook."""

    template_name = "tools/content_audit_template.html"
    extra_context = {"audit_columns": AUDIT_COLUMNS, "audit_example": AUDIT_EXAMPLE_ROWS}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        for key, slug in {
            "content_review_guide": "website-content-review-checklist",
            "outdated_content_guide": "find-outdated-website-content",
            "lastmod_guide": "sitemap-lastmod",
            "removal_guide": "remove-old-web-page",
        }.items():
            context[key] = BlogPost.objects.filter(slug=slug, status=BlogPostStatus.PUBLISHED).first()
        return context


class LastUpdatedCheckerView(TemplateView):
    """Show the dates one public page states. Shares the finder's limits and kill switch."""

    template_name = "tools/last_updated_checker.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        for key, slug in {
            "lastmod_guide": "sitemap-lastmod",
            "outdated_content_guide": "find-outdated-website-content",
            "content_review_guide": "website-content-review-checklist",
        }.items():
            context[key] = BlogPost.objects.filter(slug=slug, status=BlogPostStatus.PUBLISHED).first()
        return context

    def post(self, request, *args, **kwargs):
        context = self.get_context_data(**kwargs)
        raw = request.POST.get("page", "")[:2200]
        context["submitted"] = raw
        context["dates_outcome"] = "unavailable"
        if not settings.SITEMAP_FINDER_ENABLED:
            context["dates_error"] = "The last updated checker is paused right now. Try again later."
            return self.render_to_response(context, status=503)
        if not _sitemap_finder_slots.acquire(blocking=False):
            context["dates_error"] = "The tool is busy. Try again in a minute."
            return self.render_to_response(context, status=429)
        try:
            if not _sitemap_finder_allowed(request):
                context["dates_error"] = "Too many lookups from this connection. Wait ten minutes and try again."
                return self.render_to_response(context, status=429)
            try:
                context["dates_result"] = check_page_dates(raw)
                context["dates_outcome"] = page_dates_outcome(context["dates_result"])
            except FinderInputError as error:
                context["dates_error"] = str(error)
                context["dates_outcome"] = "input_error"
            return self.render_to_response(context)
        finally:
            _sitemap_finder_slots.release()


# One search opens up to 50 pages of somebody's website, so it has its own, lower limits.
# The default cache is per process and in memory; nothing here is written to disk.
TEXT_SEARCH_LIMITS = {"client": 8, "site": 8, "all": 40}


def _text_search_allowed(kind: str, value: str = "") -> bool:
    window = int(time_module.time() // SITEMAP_FINDER_WINDOW_SECONDS)
    key = f"text-search:{kind}:{window}:{value}"
    cache.add(key, 0, SITEMAP_FINDER_WINDOW_SECONDS)
    try:
        count = cache.incr(key)
    except ValueError:
        cache.set(key, 1, SITEMAP_FINDER_WINDOW_SECONDS)
        count = 1
    return count <= TEXT_SEARCH_LIMITS[kind]


class WebsiteTextSearchView(TemplateView):
    """Look for phrases on the pages a site's sitemap lists. Shares the finder's slot and kill switch."""

    template_name = "tools/website_text_search.html"
    preview_rows = 100

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["whole_words"] = True
        for key, slug in {
            "outdated_content_guide": "find-outdated-website-content",
            "content_review_guide": "website-content-review-checklist",
            "claude_guide": "review-website-content-with-claude",
            "pdf_guide": "find-all-pdfs-on-a-website",
        }.items():
            context[key] = BlogPost.objects.filter(slug=slug, status=BlogPostStatus.PUBLISHED).first()
        return context

    def post(self, request, *args, **kwargs):
        context = self.get_context_data(**kwargs)
        site = request.POST.get("site", "")[:2200]
        phrases = request.POST.get("phrases", "")[:MAX_PHRASE_INPUT]
        start = request.POST.get("start", "")
        start = int(start) if start.isascii() and start.isdigit() and len(start) <= 4 else 0
        context.update(
            submitted_site=site,
            submitted_phrases=phrases,
            whole_words=not request.POST.get("partial"),
            search_outcome="unavailable",
            resume_start=start,
        )
        if not settings.SITEMAP_FINDER_ENABLED:
            context["search_error"] = "The website text search is paused right now. Try again later."
            return self.render_to_response(context, status=503)
        if not _sitemap_finder_slots.acquire(blocking=False):
            context["search_error"] = "The tool is busy. Try again in a minute."
            return self.render_to_response(context, status=429)
        try:
            if not _text_search_allowed("client", _sitemap_finder_client(request)) or not _text_search_allowed("all"):
                context["search_error"] = "Too many searches in the last ten minutes. Wait ten minutes and try again."
                return self.render_to_response(context, status=429)
            try:
                result = search_site(
                    site,
                    phrases,
                    whole_words=context["whole_words"],
                    start=start,
                    allow_host=lambda host: _text_search_allowed("site", host),
                )
            except FinderInputError as error:
                context["search_error"] = str(error)
                context["search_outcome"] = "input_error"
                return self.render_to_response(context)
            context["search_outcome"] = text_search_outcome(result)
            context["search_result"] = result
            context["search_rows"] = result.matches[: self.preview_rows]
            context["search_more_rows"] = max(0, len(result.matches) - self.preview_rows)
            context["search_csv"] = result.to_csv() if result.matches else ""
            return self.render_to_response(context)
        finally:
            _sitemap_finder_slots.release()


class ContentInventoryCompareView(TemplateView):
    template_name = "tools/content_inventory_compare.html"
    extra_context = {
        "inventory_fields": [
            {
                "key": "inventory", "label": "Intended inventory",
                "hint": (
                    "Filter your content spreadsheet to the public pages you plan to review. "
                    "Copy only the page URL cells, one address per line. Leave out the column "
                    "heading, owner names and notes. If you copy the sitemap into this field, "
                    "you lose the independent list of pages you meant to include."
                ),
                "example": "https://example.com/about\nhttps://example.com/services\nhttps://example.com/contact",
            },
            {
                "key": "sitemap", "label": "Selected sitemap page URLs",
                "hint": "Page URL entries extracted from the selected sitemap, not XML or the sitemap address.",
                "example": "https://example.com/about\nhttps://example.com/services\nhttps://example.com/news",
            },
            {
                "key": "imported", "label": "Actual imported records",
                "hint": (
                    "In Staleaway, open your sitemap from the dashboard. On Sitemap Pages, copy the public "
                    "addresses from the URL column, one per line, including pages marked No under Needs Review. "
                    "Using another reminder system? Use its saved page addresses, not the original XML or email review links."
                ),
                "example": "https://example.com/about\nhttps://example.com/news\nhttps://example.com/archive",
            },
        ],
    }

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        for key, slug in {
            "sitemap_guide": "find-your-website-sitemap",
            "content_review_guide": "website-content-review-checklist",
        }.items():
            context[key] = BlogPost.objects.filter(slug=slug, status=BlogPostStatus.PUBLISHED).first()
        return context


class AccessRequiredMixin(LoginRequiredMixin):
    """Signed-in accounts need a trial, a subscription or founding status to use the app."""

    login_url = "account_login"

    def dispatch(self, request, *args, **kwargs):
        user = request.user
        if user.is_authenticated and not (user.is_superuser or user.profile.has_access):
            return redirect("billing")
        return super().dispatch(request, *args, **kwargs)


class HomeView(AccessRequiredMixin, SuccessMessageMixin, TemplateView):
    login_url = "account_login"
    template_name = "pages/home.html"
    success_message = "Sitemap saved. Import runs in the background; open its entry to check which pages appeared."

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["form"] = SitemapForm()
        context["sitemap_guide"] = BlogPost.objects.filter(
            slug="find-your-website-sitemap", status=BlogPostStatus.PUBLISHED
        ).first()
        profile = self.request.user.profile
        sitemaps = list(
            Sitemap.objects.filter(profile=profile)
            .annotate(
                page_total=Count("pages", filter=Q(pages__needs_review=True)),
                page_reviewed=Count(
                    "pages", filter=Q(pages__needs_review=True, pages__reviewed=True)
                ),
            )
            .order_by("-created_at")
        )
        for sitemap in sitemaps:
            sitemap.page_remaining = sitemap.page_total - sitemap.page_reviewed
            sitemap.review_percent = (
                round(100 * sitemap.page_reviewed / sitemap.page_total) if sitemap.page_total else 0
            )
        context["sitemaps"] = sitemaps
        context["stats"] = {
            "pages": sum(sitemap.page_total for sitemap in sitemaps),
            "reviewed": sum(sitemap.page_reviewed for sitemap in sitemaps),
            "remaining": sum(sitemap.page_remaining for sitemap in sitemaps),
        }
        context["last_email"] = profile.emails_sent.order_by("-created_at").first()
        context["send_time"] = profile.preferred_email_time or time(9, 0)
        return context

    def post(self, request, *args, **kwargs):
        form = SitemapForm(request.POST)
        if form.is_valid():
            sitemap = form.save(commit=False)
            sitemap.profile = request.user.profile
            sitemap.save()

            logger.info("Sitemap saved", sitemap_id=sitemap.pk)

            messages.success(request, self.success_message)
            return redirect("home")
        else:
            context = self.get_context_data(**kwargs)
            context["form"] = form
            return self.render_to_response(context)


class SitemapDetailView(AccessRequiredMixin, DetailView):
    login_url = "account_login"
    model = Sitemap
    template_name = "pages/sitemap_detail.html"
    context_object_name = "sitemap"

    def get_queryset(self):
        return Sitemap.objects.filter(profile=self.request.user.profile)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        pages = list(Page.objects.filter(sitemap=self.object).order_by("-needs_review", "url"))
        context["pages"] = pages
        tracked = [page for page in pages if page.needs_review]
        reviewed = sum(1 for page in tracked if page.reviewed)
        context["stats"] = {
            "pages": len(tracked),
            "reviewed": reviewed,
            "remaining": len(tracked) - reviewed,
            "excluded": len(pages) - len(tracked),
        }
        return context


FINDING_TABS = (
    (FindingStatus.OPEN, "To review"),
    (FindingStatus.APPROVED, "Approved"),
    (FindingStatus.FIXED, "Fixed"),
    (FindingStatus.DISMISSED, "Dismissed"),
)
FINDINGS_PAGE_LIMIT = 200


def _require_stale_detection(request):
    """Outside the feature's audience the pages do not exist."""
    if not stale_detection_enabled(request.user.profile):
        raise Http404


class FindingsView(AccessRequiredMixin, TemplateView):
    """Stale content findings with their evidence, for a person to approve or dismiss."""

    template_name = "pages/findings.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            _require_stale_detection(request)
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        profile = self.request.user.profile
        show = self.request.GET.get("show", FindingStatus.OPEN)
        if show not in FindingStatus.values:
            show = FindingStatus.OPEN
        sitemaps = list(Sitemap.objects.filter(profile=profile).order_by("-created_at"))
        selected = next(
            (s for s in sitemaps if str(s.pk) == self.request.GET.get("sitemap", "")), None
        )
        findings = Finding.objects.filter(profile=profile)
        if selected:
            findings = findings.filter(sitemap=selected)
        counts = dict(findings.values_list("status").annotate(total=Count("pk")))
        severity_order = {"high": 0, "medium": 1, "low": 2}
        shown = sorted(
            findings.filter(status=show).select_related("page", "sitemap")[:FINDINGS_PAGE_LIMIT],
            key=lambda finding: (severity_order.get(finding.severity, 1), -finding.pk),
        )
        open_by_sitemap = dict(
            Finding.objects.filter(profile=profile, status=FindingStatus.OPEN)
            .values_list("sitemap_id")
            .annotate(total=Count("pk"))
        )
        for sitemap in sitemaps:
            sitemap.latest_scan = freshness.latest_scan(sitemap)
            sitemap.scan_active = freshness.is_active(sitemap.latest_scan)
            sitemap.open_findings = open_by_sitemap.get(sitemap.pk, 0)
        open_findings = findings.filter(status=FindingStatus.OPEN)
        context.update(
            show=show,
            selected_sitemap=selected,
            sitemaps=sitemaps,
            findings=shown,
            tabs=[(value, label, counts.get(value, 0)) for value, label in FINDING_TABS],
            open_total=counts.get(FindingStatus.OPEN, 0),
            open_pages=open_findings.values("page_id").distinct().count(),
            scanning=any(s.scan_active for s in sitemaps),
            detection_configured=freshness_llm.configured(),
            max_pages=settings.STALE_DETECTION_MAX_PAGES,
            staff_preview=settings.STALE_DETECTION_AUDIENCE != "all",
        )
        return context


def _findings_return(request):
    target = reverse("findings")
    show = request.POST.get("show", "")
    sitemap = request.POST.get("sitemap", "")
    query = []
    if show in FindingStatus.values and show != FindingStatus.OPEN:
        query.append(f"show={show}")
    if sitemap.isdigit():
        query.append(f"sitemap={sitemap}")
    return redirect(target + ("?" + "&".join(query) if query else ""))


@require_POST
@login_required
def decide_finding(request, finding_id):
    _require_stale_detection(request)
    finding = get_object_or_404(Finding, pk=finding_id, profile=request.user.profile)
    decision = request.POST.get("decision", "")
    if decision == "fixed":
        if finding.status != FindingStatus.DISMISSED:
            freshness.mark_fixed(finding)
            messages.success(request, "Marked as fixed.")
    elif decision in {"approve", "dismiss", "reopen"}:
        freshness.decide(finding, decision)
        messages.success(
            request,
            {
                "approve": "Approved. It stays in Approved until the page is corrected.",
                "dismiss": "Dismissed. This finding will not be raised again.",
                "reopen": "Moved back to To review.",
            }[decision],
        )
    else:
        return HttpResponseBadRequest("Unknown decision")
    return _findings_return(request)


@require_POST
@login_required
def start_freshness_scan(request, pk):
    _require_stale_detection(request)
    user = request.user
    if not (user.is_superuser or user.profile.has_access):
        return redirect("billing")
    sitemap = get_object_or_404(Sitemap, pk=pk, profile=user.profile)
    try:
        freshness.start_scan(sitemap)
        messages.success(request, "Scan started. This page updates as it runs.")
    except freshness.ScanNotStarted as error:
        messages.error(request, error.message)
    return _findings_return(request)


class AccountSignupView(SignupView):
    """Account creation for invited people. Everyone else is sent to the waitlist."""

    template_name = "account/signup.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("home")
        self.invitation = waitlist.entry_for_request(request)
        if not self.invitation:
            return redirect("waitlist")
        return super().dispatch(request, *args, **kwargs)

    def get_initial(self):
        initial = super().get_initial()
        initial.setdefault("email", self.invitation.email)
        return initial

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["invitation"] = self.invitation
        context["trial_days"] = settings.TRIAL_DAYS
        return context


class WaitlistView(FormView):
    template_name = "pages/waitlist.html"
    form_class = WaitlistForm

    # One-time marker for the anonymous "request accepted" measurement. It holds only the
    # form's fixed placement, so reloading or sharing /waitlist?joined=1 counts nothing.
    receipt_cookie = "waitlist_receipt"
    receipt_max_age = 300
    form_placements = ("landing-hero", "landing-footer", "waitlist")

    def get(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("home")
        self.receipt = request.get_signed_cookie(
            self.receipt_cookie, default=None, max_age=self.receipt_max_age
        )
        response = super().get(request, *args, **kwargs)
        if self.receipt_cookie in request.COOKIES:
            response.delete_cookie(self.receipt_cookie, path=reverse("waitlist"), samesite="Lax")
            # Back/forward and restored tabs must not replay a stored receipt.
            response["Cache-Control"] = "private, no-store"
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["joined"] = self.request.GET.get("joined") == "1"
        if context["joined"] and getattr(self, "receipt", None) in self.form_placements:
            context["waitlist_receipt"] = self.receipt
        context["price"] = settings.PRO_PRICE_DISPLAY
        context["trial_days"] = settings.TRIAL_DAYS
        return context

    def form_valid(self, form):
        data = form.cleaned_data
        response = redirect(reverse("waitlist") + "?joined=1")
        if not data.get("company"):
            entry, created = waitlist.join(
                email=data["email"],
                name=data.get("name", ""),
                website=data.get("website", ""),
                note=data.get("note", ""),
                source=self.request.POST.get("source", "")[:64],
            )
            if created:
                async_task(
                    "core.tasks.notify_waitlist_signup", entry.pk, group="Waitlist Notification"
                )
                logger.info("Waitlist request recorded", entry_id=entry.pk)
            if settings.POSTHOG_API_KEY:
                # Set for new, repeated and existing-account addresses alike: a difference
                # here would reveal whether an address is already known.
                source = self.request.POST.get("source", "")
                response.set_signed_cookie(
                    self.receipt_cookie,
                    source if source in self.form_placements else "waitlist",
                    max_age=self.receipt_max_age,
                    path=reverse("waitlist"),
                    secure=settings.SITE_URL.startswith("https://"),
                    httponly=True,
                    samesite="Lax",
                )
        # Same confirmation whether the address is new, repeated or already has an account.
        return response


def accept_invite(request, token):
    entry = WaitlistEntry.objects.filter(invite_token=token).first()
    if request.user.is_authenticated:
        return redirect("home")
    if entry and entry.status == WaitlistStatus.ACCEPTED:
        messages.info(request, "This invitation was already used. Sign in to continue.")
        return redirect("account_login")
    if not entry or entry.status != WaitlistStatus.INVITED:
        messages.error(request, "That invitation link is not valid. Ask for access below.")
        return redirect("waitlist")
    request.session[waitlist.SESSION_KEY] = entry.invite_token
    return redirect("account_signup")


@require_POST
@staff_member_required
def send_waitlist_invite(request, entry_id):
    if not request.user.is_superuser:
        return redirect("home")
    entry = get_object_or_404(WaitlistEntry, pk=entry_id)
    if waitlist.send_invite(entry):
        messages.success(request, f"Invitation sent to {entry.email}.")
    else:
        messages.error(request, f"Could not invite {entry.email}.")
    return redirect("admin_panel")


BILLING_HELP = "Email rasul@staleaway.com and we will sort it out."


MAX_API_TOKENS = 20


@require_POST
@login_required
def create_api_token(request):
    profile = request.user.profile
    personal = ApiToken.objects.filter(
        profile=profile, revoked_at__isnull=True, oauth_grant__isnull=True
    )
    if personal.count() >= MAX_API_TOKENS:
        messages.error(request, "Revoke a token you no longer use before creating another.")
    else:
        record, plaintext = ApiToken.issue(profile, request.POST.get("name", ""))
        request.session["new_api_token"] = plaintext
        logger.info("API token created", profile_id=profile.pk, token_id=record.pk)
    return redirect(reverse("settings") + "#api")


@require_POST
@login_required
def revoke_api_token(request, token_id):
    from django.utils import timezone

    updated = ApiToken.objects.filter(
        profile=request.user.profile,
        pk=token_id,
        revoked_at__isnull=True,
        oauth_grant__isnull=True,
    ).update(revoked_at=timezone.now())
    if updated:
        messages.success(request, "Token revoked. Anything using it has lost access.")
    return redirect(reverse("settings") + "#api")


@require_POST
@login_required
def disconnect_oauth_app(request, grant_id):
    grant = OAuthGrant.objects.filter(
        profile=request.user.profile, pk=grant_id, revoked_at__isnull=True
    ).first()
    if grant:
        grant.revoke()
        messages.success(request, f"{grant.client.name} was disconnected.")
    return redirect(reverse("settings") + "#api")


class ApiDocsView(TemplateView):
    template_name = "pages/api_docs.html"

    def get_context_data(self, **kwargs):
        from core import services

        context = super().get_context_data(**kwargs)
        base = settings.SITE_URL.rstrip("/")
        context.update(tools=services.TOOLS, api_base=base + "/api/v1", mcp_url=base + reverse("mcp"))
        context["claude_review_guide"] = BlogPost.objects.filter(
            slug="review-website-content-with-claude", status=BlogPostStatus.PUBLISHED
        ).first()
        return context


class PricingView(TemplateView):
    template_name = "pages/pricing.html"
    extra_context = {"price": settings.PRO_PRICE_DISPLAY, "trial_days": settings.TRIAL_DAYS}


class BillingView(LoginRequiredMixin, TemplateView):
    login_url = "account_login"
    template_name = "pages/billing.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        profile = self.request.user.profile
        context.update(
            profile=profile,
            access_level=profile.access_level,
            price=settings.PRO_PRICE_DISPLAY,
            trial_days=settings.TRIAL_DAYS,
            billing_enabled=billing.billing_enabled(),
            checkout_state=self.request.GET.get("checkout", ""),
        )
        return context


@require_POST
@login_required
def billing_checkout(request):
    profile = request.user.profile
    if profile.is_grandfathered or profile.has_active_subscription:
        return redirect("billing")
    try:
        return redirect(billing.create_checkout_url(profile))
    except Exception as exc:
        logger.error(
            "Checkout could not start", error_type=type(exc).__name__, profile_id=profile.pk
        )
        messages.error(request, f"Checkout is unavailable right now. {BILLING_HELP}")
        return redirect("billing")


@require_POST
@login_required
def billing_portal(request):
    profile = request.user.profile
    try:
        return redirect(billing.create_portal_url(profile))
    except Exception as exc:
        logger.error(
            "Billing portal could not open", error_type=type(exc).__name__, profile_id=profile.pk
        )
        messages.error(request, f"Billing settings are unavailable right now. {BILLING_HELP}")
        return redirect("billing")


@csrf_exempt
@require_POST
def stripe_webhook(request):
    try:
        event = billing.construct_event(request.body, request.headers.get("Stripe-Signature", ""))
    except billing.BillingNotConfigured:
        return HttpResponse(status=503)
    except Exception:
        return HttpResponseBadRequest("Invalid signature")
    return HttpResponse(billing.handle_event(event))


class UserSettingsView(LoginRequiredMixin, SuccessMessageMixin, UpdateView):
    login_url = "account_login"
    model = Profile
    form_class = ProfileUpdateForm
    success_message = "User Profile Updated"
    success_url = reverse_lazy("settings")
    template_name = "pages/user-settings.html"

    def get_object(self):
        return self.request.user.profile

    def get_context_data(self, **kwargs):
        from core.forms import get_timezone_list
        from core.models import EmailPreference

        context = super().get_context_data(**kwargs)
        user = self.request.user

        primary_email = EmailAddress.objects.get_for_user(user, user.email)
        context["email_verified"] = primary_email.verified
        context["resend_confirmation_url"] = reverse("resend_confirmation")

        sitemaps = Sitemap.objects.filter(profile=user.profile).order_by("-created_at")
        sitemap_forms = {}
        for sitemap in sitemaps:
            sitemap_forms[sitemap.id] = SitemapSettingsForm(
                instance=sitemap, prefix=f"sitemap_{sitemap.id}"
            )

        context["sitemaps"] = sitemaps
        context["sitemap_forms"] = sitemap_forms
        context["timezones"] = get_timezone_list()
        context["email_preferences"] = EmailPreference.objects.filter(
            profile=user.profile
        ).order_by("-created_at")
        context["api_tokens"] = ApiToken.objects.filter(
            profile=user.profile, revoked_at__isnull=True, oauth_grant__isnull=True
        )
        context["oauth_grants"] = OAuthGrant.objects.filter(
            profile=user.profile, revoked_at__isnull=True
        ).select_related("client")
        # Shown once, straight after creation; only the hash is kept.
        context["new_api_token"] = self.request.session.pop("new_api_token", None)
        context["mcp_url"] = settings.SITE_URL.rstrip("/") + reverse("mcp")

        return context

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        profile_form = self.get_form()

        sitemaps = Sitemap.objects.filter(profile=request.user.profile)
        sitemap_forms = []
        for sitemap in sitemaps:
            sitemap_forms.append(
                (
                    sitemap,
                    SitemapSettingsForm(
                        request.POST, instance=sitemap, prefix=f"sitemap_{sitemap.id}"
                    ),
                )
            )

        profile_valid = profile_form.is_valid()
        sitemap_forms_valid = all(form.is_valid() for _, form in sitemap_forms)

        if profile_valid and sitemap_forms_valid:
            profile_form.save()

            logger.info(
                "User profile updated", profile_id=request.user.profile.id, email=request.user.email
            )

            updated_count = 0
            for sitemap, form in sitemap_forms:
                form.save()
                updated_count += 1

                logger.info(
                    "Sitemap settings updated",
                    profile_id=request.user.profile.id,
                    email=request.user.email,
                    sitemap_id=sitemap.id,
                    pages_per_review=sitemap.pages_per_review,
                    review_cadence=sitemap.review_cadence,
                )

            messages.success(request, "Settings updated successfully")
            return redirect(self.get_success_url())
        else:
            return self.form_invalid(profile_form)


@login_required
def resend_confirmation_email(request):
    user = request.user
    send_email_confirmation(request, user, EmailAddress.objects.get_for_user(user, user.email))

    return redirect("settings")


class BlogView(ListView):
    queryset = BlogPost.objects.filter(status=BlogPostStatus.PUBLISHED).order_by(
        "-created_at", "-pk"
    )
    template_name = "blog/blog_posts.html"
    context_object_name = "blog_posts"


class BlogPostView(DetailView):
    queryset = BlogPost.objects.filter(status=BlogPostStatus.PUBLISHED)
    template_name = "blog/blog_post.html"
    context_object_name = "blog_post"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["repository_authored"] = is_repository_post(self.object)
        return context


@login_required
def review_page_redirect(request, page_id):
    from django.utils import timezone

    try:
        page = Page.objects.get(id=page_id, profile=request.user.profile)

        page.reviewed = True
        page.reviewed_at = timezone.now()
        page.save(update_fields=["reviewed", "reviewed_at"])

        return redirect(page.url)
    except Page.DoesNotExist:
        messages.error(request, "Page not found or you don't have permission to access it.")
        return redirect("home")


class AdminPanelView(UserPassesTestMixin, TemplateView):
    template_name = "pages/admin-panel.html"
    login_url = "account_login"

    def test_func(self):
        return self.request.user.is_superuser

    def handle_no_permission(self):
        messages.error(self.request, "You don't have permission to access this page.")
        return redirect("home")

    def get_context_data(self, **kwargs):
        from datetime import timedelta

        from django.contrib.auth.models import User
        from django.db.models import Count
        from django.utils import timezone

        context = super().get_context_data(**kwargs)

        now = timezone.now()
        week_ago = now - timedelta(days=7)
        month_ago = now - timedelta(days=30)

        total_users = User.objects.count()
        total_profiles = Profile.objects.count()
        total_sitemaps = Sitemap.objects.count()
        total_pages = Page.objects.count()
        total_feedback = Feedback.objects.count()

        new_users_week = User.objects.filter(date_joined__gte=week_ago).count()
        new_users_month = User.objects.filter(date_joined__gte=month_ago).count()

        users_with_sitemaps = Profile.objects.filter(sitemap__isnull=False).distinct().count()

        pages_reviewed = Page.objects.filter(reviewed=True).count()
        pages_unreviewed = Page.objects.filter(reviewed=False).count()

        recent_users = User.objects.select_related("profile").order_by("-date_joined")[:10]
        recent_feedback = Feedback.objects.select_related("profile__user").order_by("-created_at")[
            :10
        ]
        recent_sitemaps = Sitemap.objects.select_related("profile__user").order_by("-created_at")[
            :10
        ]

        top_users_by_pages = (
            Profile.objects.annotate(page_count=Count("pages"))
            .filter(page_count__gt=0)
            .order_by("-page_count")[:10]
        )

        context.update(
            {
                "total_users": total_users,
                "total_profiles": total_profiles,
                "total_sitemaps": total_sitemaps,
                "total_pages": total_pages,
                "total_feedback": total_feedback,
                "new_users_week": new_users_week,
                "new_users_month": new_users_month,
                "users_with_sitemaps": users_with_sitemaps,
                "pages_reviewed": pages_reviewed,
                "pages_unreviewed": pages_unreviewed,
                "recent_users": recent_users,
                "recent_feedback": recent_feedback,
                "recent_sitemaps": recent_sitemaps,
                "top_users_by_pages": top_users_by_pages,
                "waitlist_entries": WaitlistEntry.objects.exclude(
                    status=WaitlistStatus.ACCEPTED
                )[:50],
                "waitlist_pending": WaitlistEntry.objects.filter(
                    status=WaitlistStatus.PENDING
                ).count(),
            }
        )

        logger.info(
            "Admin panel accessed",
            email=self.request.user.email,
            profile_id=self.request.user.profile.id,
        )

        return context


@staff_member_required
def send_test_email(request):
    if not request.user.is_superuser:
        messages.error(request, "You don't have permission to perform this action.")
        return redirect("home")

    if request.method == "POST":
        profile_id = request.user.profile.id

        async_task(
            "core.tasks.send_page_email_to_profile",
            profile_id=profile_id,
            group="Send Test Email",
        )

        logger.info(
            "Test email queued",
            email=request.user.email,
            profile_id=profile_id,
        )

        messages.success(request, f"Test email queued and will be sent to {request.user.email}!")

    return redirect("admin_panel")


@staff_member_required
def trigger_schedule_review_emails(request):
    if not request.user.is_superuser:
        messages.error(request, "You don't have permission to perform this action.")
        return redirect("home")

    if request.method == "POST":
        async_task(
            "core.tasks.schedule_review_emails",
            group="Schedule Review Emails",
        )

        logger.info(
            "Schedule review emails task triggered",
            email=request.user.email,
            profile_id=request.user.profile.id,
        )

        messages.success(request, "Review email scheduling task has been queued!")

    return redirect("admin_panel")


@staff_member_required
def trigger_schedule_sitemap_reparse(request):
    if not request.user.is_superuser:
        messages.error(request, "You don't have permission to perform this action.")
        return redirect("home")

    if request.method == "POST":
        async_task(
            "core.tasks.schedule_sitemap_reparse",
            group="Schedule Sitemap Reparse",
        )

        logger.info(
            "Schedule sitemap reparse task triggered",
            email=request.user.email,
            profile_id=request.user.profile.id,
        )

        messages.success(request, "Sitemap reparse scheduling task has been queued!")

    return redirect("admin_panel")
