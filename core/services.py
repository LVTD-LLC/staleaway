"""Every account action, in one place.

The REST API (``core/api/v1.py``) and the MCP endpoint (``core/mcp.py``) both call the
functions registered here, so an action added to ``TOOLS`` is available through both and
cannot behave differently between them. Each function takes the acting ``Profile`` first
and only ever touches that profile's data.
"""

import zoneinfo
from collections.abc import Callable
from dataclasses import dataclass
from datetime import time
from typing import Literal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator, validate_email
from django.utils import timezone
from ninja import Schema
from pydantic import Field

from core import billing, features, freshness
from core.choices import FindingStatus, ReviewCadence, ScanTrigger
from core.models import EmailPreference, Feedback, Finding, Page, Profile, Sitemap

MAX_PAGE_LIMIT = 200


class ServiceError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def _site(path: str) -> str:
    return settings.SITE_URL.rstrip("/") + path


def _iso(value):
    return value.isoformat() if value else None


def _sitemap(profile: Profile, sitemap_id: int) -> Sitemap:
    sitemap = Sitemap.objects.filter(profile=profile, pk=sitemap_id).first()
    if not sitemap:
        raise ServiceError("not_found", "No sitemap with that id on this account.", 404)
    return sitemap


def _sitemap_out(sitemap: Sitemap) -> dict:
    pages = Page.objects.filter(sitemap=sitemap, needs_review=True)
    total = pages.count()
    reviewed = pages.filter(reviewed=True).count()
    return {
        "id": sitemap.pk,
        "sitemap_url": sitemap.sitemap_url,
        "review_cadence": sitemap.review_cadence,
        "pages_per_review": sitemap.pages_per_review,
        "import_status": sitemap.import_status,
        "pages_tracked": total,
        "pages_reviewed": reviewed,
        "pages_remaining": total - reviewed,
        "created_at": _iso(sitemap.created_at),
        "url": _site(f"/sitemap/{sitemap.pk}"),
    }


def _page_out(page: Page) -> dict:
    return {
        "id": page.pk,
        "sitemap_id": page.sitemap_id,
        "url": page.url,
        "needs_review": page.needs_review,
        "reviewed": page.reviewed,
        "reviewed_at": _iso(page.reviewed_at),
        "last_review_email_sent_at": _iso(page.last_review_email_sent_at),
    }


def _recipient_out(recipient: EmailPreference) -> dict:
    return {
        "id": recipient.pk,
        "email_address": recipient.email_address,
        "enabled": recipient.enabled,
    }


# --- inputs -------------------------------------------------------------------------------


class Empty(Schema):
    pass


class UpdateAccountIn(Schema):
    first_name: str | None = Field(None, max_length=30)
    last_name: str | None = Field(None, max_length=30)
    timezone: str | None = Field(None, description="IANA timezone, e.g. Europe/London")
    preferred_email_time: str | None = Field(
        None, description="Local send time as HH:MM (24-hour)", pattern=r"^\d{2}:\d{2}$"
    )


class AddSitemapIn(Schema):
    sitemap_url: str = Field(
        ..., description="Full address of a public XML sitemap", max_length=200
    )


class SitemapIdIn(Schema):
    sitemap_id: int


class UpdateSitemapIn(Schema):
    sitemap_id: int
    review_cadence: Literal["daily", "weekly", "monthly"] | None = None
    pages_per_review: int | None = Field(None, ge=1, le=50)


class ListPagesIn(Schema):
    sitemap_id: int
    status: Literal["all", "to_review", "reviewed", "skipped"] = Field(
        "all",
        description="to_review: tracked and not yet reviewed. skipped: marked as not needing review.",
    )
    limit: int = Field(50, ge=1, le=MAX_PAGE_LIMIT)
    offset: int = Field(0, ge=0)


class SetPagesNeedReviewIn(Schema):
    page_ids: list[int] = Field(..., min_length=1, max_length=500)
    needs_review: bool = Field(..., description="False removes the pages from future review emails")


class SetPageReviewedIn(Schema):
    page_id: int
    reviewed: bool = True


class AddRecipientIn(Schema):
    email_address: str = Field(..., max_length=254)


class UpdateRecipientIn(Schema):
    recipient_id: int
    enabled: bool


class RecipientIdIn(Schema):
    recipient_id: int


class FeedbackIn(Schema):
    feedback: str = Field(..., min_length=1, max_length=5000)


# --- actions ------------------------------------------------------------------------------


def get_account(profile: Profile, data: Empty) -> dict:
    user = profile.user
    return {
        "email": user.email,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "timezone": profile.timezone,
        "preferred_email_time": (profile.preferred_email_time or time(9, 0)).strftime("%H:%M"),
        "access_level": profile.access_level,
        "has_access": profile.has_access or user.is_superuser,
        "trial_ends_at": _iso(profile.trial_ends_at),
    }


def update_account(profile: Profile, data: UpdateAccountIn) -> dict:
    user = profile.user
    if data.timezone is not None:
        try:
            zoneinfo.ZoneInfo(data.timezone)
        except (zoneinfo.ZoneInfoNotFoundError, ValueError) as error:
            raise ServiceError(
                "invalid_timezone", "Use an IANA timezone such as Europe/London."
            ) from error
        profile.timezone = data.timezone
    if data.preferred_email_time is not None:
        try:
            hour, minute = (int(part) for part in data.preferred_email_time.split(":"))
            profile.preferred_email_time = time(hour, minute)
        except ValueError as error:
            raise ServiceError("invalid_time", "Use a 24-hour time such as 09:30.") from error
    if data.first_name is not None:
        user.first_name = data.first_name
    if data.last_name is not None:
        user.last_name = data.last_name
    user.save(update_fields=["first_name", "last_name"])
    profile.save(update_fields=["timezone", "preferred_email_time"])
    return get_account(profile, Empty())


def list_sitemaps(profile: Profile, data: Empty) -> dict:
    sitemaps = Sitemap.objects.filter(profile=profile).order_by("-created_at")
    return {"sitemaps": [_sitemap_out(sitemap) for sitemap in sitemaps]}


def get_sitemap(profile: Profile, data: SitemapIdIn) -> dict:
    return _sitemap_out(_sitemap(profile, data.sitemap_id))


def add_sitemap(profile: Profile, data: AddSitemapIn) -> dict:
    url = data.sitemap_url.strip()
    try:
        URLValidator(schemes=["http", "https"])(url)
    except ValidationError as error:
        raise ServiceError(
            "invalid_url", "Enter the full http(s) address of an XML sitemap."
        ) from error
    if Sitemap.objects.filter(profile=profile, sitemap_url=url).exists():
        raise ServiceError("duplicate", "That sitemap is already on this account.", 409)
    # Saving queues the background import; pages appear once it has run.
    return _sitemap_out(Sitemap.objects.create(profile=profile, sitemap_url=url))


def update_sitemap(profile: Profile, data: UpdateSitemapIn) -> dict:
    sitemap = _sitemap(profile, data.sitemap_id)
    if data.review_cadence is not None:
        sitemap.review_cadence = ReviewCadence(data.review_cadence)
    if data.pages_per_review is not None:
        sitemap.pages_per_review = data.pages_per_review
    sitemap.save(update_fields=["review_cadence", "pages_per_review"])
    return _sitemap_out(sitemap)


def delete_sitemap(profile: Profile, data: SitemapIdIn) -> dict:
    sitemap = _sitemap(profile, data.sitemap_id)
    sitemap.delete()
    return {"deleted": True, "sitemap_id": data.sitemap_id}


def list_pages(profile: Profile, data: ListPagesIn) -> dict:
    sitemap = _sitemap(profile, data.sitemap_id)
    pages = Page.objects.filter(profile=profile, sitemap=sitemap).order_by("url", "pk")
    if data.status == "to_review":
        pages = pages.filter(needs_review=True, reviewed=False)
    elif data.status == "reviewed":
        pages = pages.filter(reviewed=True)
    elif data.status == "skipped":
        pages = pages.filter(needs_review=False)
    total = pages.count()
    window = pages[data.offset : data.offset + data.limit]
    return {
        "total": total,
        "limit": data.limit,
        "offset": data.offset,
        "pages": [_page_out(page) for page in window],
    }


def set_pages_need_review(profile: Profile, data: SetPagesNeedReviewIn) -> dict:
    updated = Page.objects.filter(profile=profile, pk__in=data.page_ids).update(
        needs_review=data.needs_review
    )
    if not updated:
        raise ServiceError("not_found", "None of those pages belong to this account.", 404)
    return {"updated": updated, "needs_review": data.needs_review}


def set_page_reviewed(profile: Profile, data: SetPageReviewedIn) -> dict:
    page = Page.objects.filter(profile=profile, pk=data.page_id).first()
    if not page:
        raise ServiceError("not_found", "No page with that id on this account.", 404)
    page.reviewed = data.reviewed
    page.reviewed_at = timezone.now() if data.reviewed else None
    page.save(update_fields=["reviewed", "reviewed_at"])
    return _page_out(page)


def list_recipients(profile: Profile, data: Empty) -> dict:
    recipients = EmailPreference.objects.filter(profile=profile).order_by("-created_at")
    return {
        "recipients": [_recipient_out(recipient) for recipient in recipients],
        "note": "If no address is enabled, review emails go to the account email.",
    }


def add_recipient(profile: Profile, data: AddRecipientIn) -> dict:
    address = data.email_address.strip().lower()
    try:
        validate_email(address)
    except ValidationError as error:
        raise ServiceError("invalid_email", "Enter a valid email address.") from error
    if EmailPreference.objects.filter(profile=profile, email_address=address).exists():
        raise ServiceError("duplicate", "This email address is already added.", 409)
    return _recipient_out(
        EmailPreference.objects.create(profile=profile, email_address=address, enabled=True)
    )


def _recipient(profile: Profile, recipient_id: int) -> EmailPreference:
    recipient = EmailPreference.objects.filter(profile=profile, pk=recipient_id).first()
    if not recipient:
        raise ServiceError("not_found", "No recipient with that id on this account.", 404)
    return recipient


def update_recipient(profile: Profile, data: UpdateRecipientIn) -> dict:
    recipient = _recipient(profile, data.recipient_id)
    recipient.enabled = data.enabled
    recipient.save(update_fields=["enabled"])
    return _recipient_out(recipient)


def delete_recipient(profile: Profile, data: RecipientIdIn) -> dict:
    _recipient(profile, data.recipient_id).delete()
    return {"deleted": True, "recipient_id": data.recipient_id}


def get_billing(profile: Profile, data: Empty) -> dict:
    return {
        "access_level": profile.access_level,
        "has_access": profile.has_access or profile.user.is_superuser,
        "price_per_month_usd": settings.PRO_PRICE_DISPLAY,
        "trial_ends_at": _iso(profile.trial_ends_at),
        "trial_days_left": profile.trial_days_left,
        "subscription_status": profile.subscription_status or None,
        "current_period_end": _iso(profile.subscription_current_period_end),
        "cancel_at_period_end": profile.subscription_cancel_at_period_end,
        "billing_page": _site("/billing"),
    }


def create_checkout_link(profile: Profile, data: Empty) -> dict:
    if profile.is_grandfathered or profile.has_active_subscription:
        raise ServiceError("not_needed", "This account already has Pro.", 409)
    try:
        url = billing.create_checkout_url(profile)
    except Exception as error:
        raise ServiceError(
            "billing_unavailable", "Checkout is unavailable right now.", 503
        ) from error
    return {"url": url, "note": "A person must open this link and enter payment details."}


def create_billing_portal_link(profile: Profile, data: Empty) -> dict:
    try:
        url = billing.create_portal_url(profile)
    except Exception as error:
        raise ServiceError(
            "billing_unavailable", "There is no subscription to manage on this account.", 409
        ) from error
    return {"url": url, "note": "A person must open this link to change or cancel the plan."}


def submit_feedback(profile: Profile, data: FeedbackIn) -> dict:
    Feedback.objects.create(profile=profile, feedback=data.feedback, page="api")
    return {"received": True}


# --- stale content detection (staff preview) ----------------------------------------------


class ListFindingsIn(Schema):
    status: Literal["open", "approved", "dismissed", "fixed", "all"] = Field(
        "open",
        description="open: waiting for a decision. approved: agreed, not fixed yet.",
    )
    sitemap_id: int | None = None
    limit: int = Field(50, ge=1, le=MAX_PAGE_LIMIT)
    offset: int = Field(0, ge=0)


class FindingIdIn(Schema):
    finding_id: int


class DecideFindingIn(Schema):
    finding_id: int
    decision: Literal["approve", "dismiss", "reopen"] = Field(
        ...,
        description="approve: the finding is right and should be fixed. dismiss: it is wrong "
        "or not worth fixing; it will not be raised again. reopen: undo either.",
    )
    note: str = Field("", max_length=2000, description="Optional reason, kept with the finding")


def _finding_out(finding: Finding) -> dict:
    return {
        "id": finding.pk,
        "sitemap_id": finding.sitemap_id,
        "page_id": finding.page_id,
        "page_url": finding.page.url,
        "kind": finding.kind,
        "category": finding.category,
        "severity": finding.severity,
        "status": finding.status,
        "title": finding.title,
        "explanation": finding.explanation,
        "original_text": finding.original_text,
        "suggested_text": finding.suggested_text,
        "evidence": finding.evidence,
        "found_at": _iso(finding.created_at),
        "decided_at": _iso(finding.decided_at),
        "decision_note": finding.decision_note,
        "fixed_at": _iso(finding.fixed_at),
        "url": _site(f"/findings?show={finding.status}#finding-{finding.pk}"),
    }


def _scan_out(scan) -> dict:
    return {
        "id": scan.pk,
        "sitemap_id": scan.sitemap_id,
        "status": scan.status,
        "trigger": scan.trigger,
        "pages_total": len(scan.page_ids),
        "pages_checked": scan.pages_checked,
        "pages_failed": scan.pages_failed,
        "findings_new": scan.findings_new,
        "findings_fixed": scan.findings_fixed,
        "message": scan.message,
        "started_at": _iso(scan.started_at),
        "finished_at": _iso(scan.finished_at),
    }


def _finding(profile: Profile, finding_id: int) -> Finding:
    finding = Finding.objects.select_related("page").filter(profile=profile, pk=finding_id).first()
    if not finding:
        raise ServiceError("not_found", "No finding with that id on this account.", 404)
    return finding


def list_findings(profile: Profile, data: ListFindingsIn) -> dict:
    findings = Finding.objects.filter(profile=profile).select_related("page")
    if data.sitemap_id is not None:
        findings = findings.filter(sitemap=_sitemap(profile, data.sitemap_id))
    if data.status != "all":
        findings = findings.filter(status=data.status)
    findings = findings.order_by("-created_at", "-pk")
    total = findings.count()
    return {
        "total": total,
        "limit": data.limit,
        "offset": data.offset,
        "findings": [
            _finding_out(finding) for finding in findings[data.offset : data.offset + data.limit]
        ],
    }


def get_finding(profile: Profile, data: FindingIdIn) -> dict:
    return _finding_out(_finding(profile, data.finding_id))


def decide_finding(profile: Profile, data: DecideFindingIn) -> dict:
    finding = _finding(profile, data.finding_id)
    return _finding_out(freshness.decide(finding, data.decision, data.note))


def mark_finding_fixed(profile: Profile, data: FindingIdIn) -> dict:
    finding = _finding(profile, data.finding_id)
    if finding.status == FindingStatus.DISMISSED:
        raise ServiceError("dismissed", "This finding was dismissed. Reopen it first.", 409)
    return _finding_out(freshness.mark_fixed(finding))


def start_freshness_scan(profile: Profile, data: SitemapIdIn) -> dict:
    sitemap = _sitemap(profile, data.sitemap_id)
    try:
        return _scan_out(freshness.start_scan(sitemap, ScanTrigger.API))
    except freshness.ScanNotStarted as error:
        status = 503 if error.code == "not_configured" else 409
        raise ServiceError(error.code, error.message, status) from error


def get_freshness_scan(profile: Profile, data: SitemapIdIn) -> dict:
    scan = freshness.latest_scan(_sitemap(profile, data.sitemap_id))
    if not scan:
        raise ServiceError("not_found", "This sitemap has not been scanned yet.", 404)
    return _scan_out(scan)


# --- registry -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Tool:
    name: str
    title: str
    description: str
    input: type[Schema]
    handler: Callable[[Profile, Schema], dict]
    method: str
    path: str
    read_only: bool = False
    destructive: bool = False
    # Account and billing actions stay available after a trial ends.
    needs_access: bool = True
    # Set for actions that only exist for accounts inside a feature's audience.
    feature: str = ""


TOOLS: tuple[Tool, ...] = (
    Tool(
        "get_account",
        "Get account",
        "Account email, name, timezone, send time and access level.",
        Empty,
        get_account,
        "GET",
        "/account",
        read_only=True,
        needs_access=False,
    ),
    Tool(
        "update_account",
        "Update account",
        "Change name, timezone or the local time review emails are sent.",
        UpdateAccountIn,
        update_account,
        "PATCH",
        "/account",
        needs_access=False,
    ),
    Tool(
        "list_sitemaps",
        "List sitemaps",
        "Every sitemap on the account with its schedule and review progress.",
        Empty,
        list_sitemaps,
        "GET",
        "/sitemaps",
        read_only=True,
    ),
    Tool(
        "add_sitemap",
        "Add sitemap",
        "Add a public XML sitemap. Its pages are imported in the background; call get_sitemap or list_pages afterwards to see them.",
        AddSitemapIn,
        add_sitemap,
        "POST",
        "/sitemaps",
    ),
    Tool(
        "get_sitemap",
        "Get sitemap",
        "One sitemap with its schedule, import status and review progress.",
        SitemapIdIn,
        get_sitemap,
        "GET",
        "/sitemaps/{sitemap_id}",
        read_only=True,
    ),
    Tool(
        "update_sitemap",
        "Update sitemap schedule",
        "Change how often a sitemap's review email is sent and how many pages it includes.",
        UpdateSitemapIn,
        update_sitemap,
        "PATCH",
        "/sitemaps/{sitemap_id}",
    ),
    Tool(
        "delete_sitemap",
        "Delete sitemap",
        "Permanently delete a sitemap and all of its pages and review history.",
        SitemapIdIn,
        delete_sitemap,
        "DELETE",
        "/sitemaps/{sitemap_id}",
        destructive=True,
    ),
    Tool(
        "list_pages",
        "List pages",
        "Pages of one sitemap, filterable by review status, with pagination.",
        ListPagesIn,
        list_pages,
        "GET",
        "/sitemaps/{sitemap_id}/pages",
        read_only=True,
    ),
    Tool(
        "set_pages_need_review",
        "Include or skip pages",
        "Mark pages as needing review or as never needing it. Skipped pages stop appearing in review emails.",
        SetPagesNeedReviewIn,
        set_pages_need_review,
        "POST",
        "/pages/needs-review",
    ),
    Tool(
        "set_page_reviewed",
        "Mark page reviewed",
        "Record that a page has been reviewed, or undo that. Only mark a page reviewed after a person or a verified check has actually confirmed its content.",
        SetPageReviewedIn,
        set_page_reviewed,
        "POST",
        "/pages/{page_id}/reviewed",
    ),
    Tool(
        "list_recipients",
        "List recipients",
        "Email addresses that receive review emails.",
        Empty,
        list_recipients,
        "GET",
        "/recipients",
        read_only=True,
    ),
    Tool(
        "add_recipient",
        "Add recipient",
        "Add an email address that receives every review email for this account.",
        AddRecipientIn,
        add_recipient,
        "POST",
        "/recipients",
    ),
    Tool(
        "update_recipient",
        "Enable or disable recipient",
        "Turn review emails on or off for one address.",
        UpdateRecipientIn,
        update_recipient,
        "PATCH",
        "/recipients/{recipient_id}",
    ),
    Tool(
        "delete_recipient",
        "Remove recipient",
        "Remove an address from review emails.",
        RecipientIdIn,
        delete_recipient,
        "DELETE",
        "/recipients/{recipient_id}",
        destructive=True,
    ),
    Tool(
        "get_billing",
        "Get billing status",
        "Plan, trial and subscription status.",
        Empty,
        get_billing,
        "GET",
        "/billing",
        read_only=True,
        needs_access=False,
    ),
    Tool(
        "create_checkout_link",
        "Create checkout link",
        "Create a Stripe Checkout link to subscribe to Pro. A person must open it.",
        Empty,
        create_checkout_link,
        "POST",
        "/billing/checkout",
        needs_access=False,
    ),
    Tool(
        "create_billing_portal_link",
        "Create billing portal link",
        "Create a Stripe link to update the card, download invoices or cancel. A person must open it.",
        Empty,
        create_billing_portal_link,
        "POST",
        "/billing/portal",
        needs_access=False,
    ),
    Tool(
        "submit_feedback",
        "Send feedback",
        "Send feedback or a problem report to the Staleaway team.",
        FeedbackIn,
        submit_feedback,
        "POST",
        "/feedback",
        needs_access=False,
    ),
)

# Not released to every account. These are routed like any other action but answer
# "not found" outside the feature's audience, and are left out of the public OpenAPI
# document, the public docs and other accounts' MCP tool lists. To release one, move it
# into TOOLS and drop its ``feature``.
PREVIEW_TOOLS: tuple[Tool, ...] = (
    Tool(
        "list_findings",
        "List findings",
        "Statements on the site that look out of date, each with the exact original text, the evidence and a suggested replacement. Defaults to findings waiting for a decision.",
        ListFindingsIn,
        list_findings,
        "GET",
        "/findings",
        read_only=True,
        feature=features.STALE_DETECTION,
    ),
    Tool(
        "get_finding",
        "Get finding",
        "One finding with its original text, evidence, suggested replacement and status.",
        FindingIdIn,
        get_finding,
        "GET",
        "/findings/{finding_id}",
        read_only=True,
        feature=features.STALE_DETECTION,
    ),
    Tool(
        "decide_finding",
        "Approve or dismiss finding",
        "Record the person's decision on a finding. Approve only when the person agreed or you verified the evidence yourself. Nothing on the website changes.",
        DecideFindingIn,
        decide_finding,
        "POST",
        "/findings/{finding_id}/decision",
        feature=features.STALE_DETECTION,
    ),
    Tool(
        "mark_finding_fixed",
        "Mark finding fixed",
        "Record that the correction is live on the website. Call it after the change is published, not when a pull request is opened.",
        FindingIdIn,
        mark_finding_fixed,
        "POST",
        "/findings/{finding_id}/fixed",
        feature=features.STALE_DETECTION,
    ),
    Tool(
        "start_freshness_scan",
        "Scan sitemap for stale content",
        "Start a background scan that reads the sitemap's pages and looks for contradictions and passed dates. Poll get_freshness_scan for progress.",
        SitemapIdIn,
        start_freshness_scan,
        "POST",
        "/sitemaps/{sitemap_id}/freshness-scan",
        feature=features.STALE_DETECTION,
    ),
    Tool(
        "get_freshness_scan",
        "Get latest stale content scan",
        "Status, page counts and number of new findings of the sitemap's most recent scan.",
        SitemapIdIn,
        get_freshness_scan,
        "GET",
        "/sitemaps/{sitemap_id}/freshness-scan",
        read_only=True,
        feature=features.STALE_DETECTION,
    ),
)
ALL_TOOLS = TOOLS + PREVIEW_TOOLS
TOOLS_BY_NAME = {tool.name: tool for tool in ALL_TOOLS}


def tools_for(profile: Profile) -> tuple[Tool, ...]:
    """The actions this account can see: the released ones plus its preview features."""
    return TOOLS + tuple(
        tool for tool in PREVIEW_TOOLS if features.enabled(tool.feature, profile)
    )


def run(tool: Tool, profile: Profile, arguments: dict) -> dict:
    """Validate arguments, enforce access and run one action for ``profile``."""
    from pydantic import ValidationError as PydanticValidationError

    if tool.feature and not features.enabled(tool.feature, profile):
        # Indistinguishable from a path that does not exist.
        raise ServiceError("not_found", "Not found.", 404)
    if tool.needs_access and not (profile.has_access or profile.user.is_superuser):
        raise ServiceError(
            "payment_required",
            f"The free trial has ended. Subscribe at {_site('/billing')} to continue.",
            402,
        )
    try:
        data = tool.input(**(arguments or {}))
    except PydanticValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in item['loc']) or 'input'}: {item['msg']}"
            for item in error.errors()
        )
        raise ServiceError("invalid_input", problems, 422) from error
    return tool.handler(profile, data)
