"""Stale content detection: find statements on a site that are out of date.

A scan of one sitemap runs as a chain of short background steps (the queue kills tasks
after 90 seconds), each claimed by number so a redelivered task does nothing:

1. Read pages a few at a time. For each page whose text changed since the last scan, ask
   the model for the checkable statements it makes and for dates that have passed.
2. Compare the stored statements of every page of the sitemap, one batch per step, and ask
   the model which ones contradict each other.
3. Record findings, mark earlier findings fixed when their words are gone, finish.

Nothing the model says is trusted on its own. A statement is kept only when its quote is
really on the page, a passed date must parse and lie in the past, and a contradiction must
point at two stored statements with different values on different pages. Findings are
suggestions for a person to approve or dismiss; Staleaway never edits a website.
"""

import hashlib
import re
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, timedelta
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone
from django_q.tasks import async_task

from core import freshness_llm
from core.choices import FindingKind, FindingSeverity, FindingStatus, ScanStatus, ScanTrigger
from core.models import Finding, FreshnessScan, Page, PageFacts, Sitemap
from core.page_dates import (
    PAGE_ACCEPT,
    PAGE_MAX_BYTES,
    REDIRECT_STATUSES,
    _decode,
    _redirect_target,
    normalize_page_url,
)
from core.sitemap_finder import FinderInputError, fetch_with_headers, resolve_public_address
from staleaway.utils import get_staleaway_logger

logger = get_staleaway_logger(__name__)

# Part of the page hash: raise it when the extraction prompt changes so pages are re-read.
EXTRACTION_VERSION = "1"
MAX_TEXT_CHARS = 14_000
MIN_TEXT_CHARS = 200
MIN_QUOTE_CHARS = 12
MAX_QUOTE_CHARS = 300
BATCH_SIZE = 5
PAGE_FETCH_SECONDS = 10
MAX_REDIRECTS = 3
# Statements older than this are left out of comparisons until their page is read again.
FACT_TTL_DAYS = 45
MAX_COMPARE_FACTS = 400
MAX_PAGES_PER_CONTRADICTION = 10
MIN_CONFIDENCE = 0.7
# A scan that has not moved for this long is treated as dead and may be replaced.
STALLED_AFTER = timedelta(minutes=15)
MANUAL_COOLDOWN = timedelta(minutes=5)
STEP_TASK = "core.tasks.run_freshness_scan_step"

_TRANSLATE = str.maketrans(
    {
        "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
        "\u2013": "-", "\u2014": "-", "\u2212": "-", "\u00a0": " ", "\u200b": "",
    }
)  # fmt: skip
_SPACE_RE = re.compile(r"\s+")


class ScanNotStarted(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


class PageUnreadable(Exception):
    pass


def normalize(text: str) -> str:
    """Fold case, spacing and typographic variants so a quote can be matched to its page."""
    text = unicodedata.normalize("NFKC", text or "").translate(_TRANSLATE)
    return _SPACE_RE.sub(" ", text).strip().casefold()


def _digest(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()


def extract_text(html: str) -> tuple[str, str]:
    """Return (title, visible text) of a page, capped in length."""
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(" ", strip=True)[:300] if soup.title else ""
    for tag in soup(["script", "style", "noscript", "template", "svg", "iframe", "head"]):
        tag.decompose()
    text = _SPACE_RE.sub(" ", soup.get_text(" ", strip=True)).strip()
    return title, text[:MAX_TEXT_CHARS]


def fetch_page(  # noqa: C901 - one bounded loop with an outcome per response type
    url: str, *, resolver=None, page_fetcher=None, clock=time.monotonic
) -> str:
    """Read one public HTTPS page as text, following a few redirects on the same site.

    Uses the sitemap finder's fetch, which pins each connection to an address checked as
    public, so a sitemap cannot point the scanner at an internal service.
    """
    page_fetcher = page_fetcher or fetch_with_headers
    deadline = clock() + PAGE_FETCH_SECONDS
    if resolver is None:

        def resolver(name):
            return resolve_public_address(name, deadline=deadline, clock=clock)

    try:
        host, path = normalize_page_url(url)
        current = f"https://{host}{path}"
        visited: set[str] = set()
        while True:
            visited.add(current)
            status, headers, body = page_fetcher(
                host, resolver(host), path, PAGE_MAX_BYTES, deadline, accept=PAGE_ACCEPT
            )
            if status in REDIRECT_STATUSES:
                target = _redirect_target(current, headers.get("Location", "").strip())
                following = f"https://{target[0]}{target[1]}" if target else ""
                if not target or following in visited or len(visited) > MAX_REDIRECTS:
                    raise PageUnreadable("redirect")
                host, path = target
                current = following
                continue
            if status != 200:
                raise PageUnreadable(f"HTTP {status}")
            content_type = headers.get("Content-Type", "").lower()
            if content_type and "html" not in content_type:
                raise PageUnreadable("not html")
            text, _truncated = _decode(body, headers)
            if text is None:
                raise PageUnreadable("undecodable")
            return text
    except PageUnreadable:
        raise
    except FinderInputError as error:
        raise PageUnreadable("address") from error
    except Exception as error:  # noqa: BLE001 - every network failure is one outcome
        raise PageUnreadable(type(error).__name__) from error


# --- reading one page ---------------------------------------------------------------------


@dataclass
class PageReading:
    page_id: int
    ok: bool
    title: str = ""
    text_norm: str = ""
    content_hash: str = ""
    extraction: dict | None = None  # None means the stored facts are still valid
    error: str = ""


def _valid_quote(quote, text_norm: str) -> str:
    if not isinstance(quote, str):
        return ""
    quote = _SPACE_RE.sub(" ", quote).strip()
    if not MIN_QUOTE_CHARS <= len(quote) <= MAX_QUOTE_CHARS:
        return ""
    return quote if normalize(quote) in text_norm else ""


def _clean_fact(item, text_norm: str) -> dict | None:
    if not isinstance(item, dict):
        return None
    quote = _valid_quote(item.get("quote"), text_norm)
    subject, attribute, value = (
        str(item.get(key) or "").strip()[:160] for key in ("subject", "attribute", "value")
    )
    category = item.get("category")
    if not (quote and subject and attribute and value) or category not in freshness_llm.CATEGORIES:
        return None
    return {
        "category": category,
        "subject": subject,
        "attribute": attribute,
        "value": value,
        "quote": quote,
    }


def _clean_expired(item, text_norm: str, today: date) -> dict | None:
    if not isinstance(item, dict):
        return None
    quote = _valid_quote(item.get("quote"), text_norm)
    reason = str(item.get("reason") or "").strip()[:400]
    try:
        passed = date.fromisoformat(str(item.get("date") or ""))
    except ValueError:
        return None
    if not quote or not reason or passed >= today:
        return None
    severity = item.get("severity")
    return {
        "quote": quote,
        "date": passed.isoformat(),
        "title": str(item.get("title") or "").strip()[:200] or "Date has passed",
        "reason": reason,
        "suggested_text": str(item.get("suggested_text") or "").strip()[:400],
        "severity": severity if severity in freshness_llm.SEVERITIES else "medium",
    }


def clean_extraction(raw: dict, text_norm: str, today: date) -> dict:
    """Keep only statements whose quote is on the page and dates that have really passed."""
    facts, seen = [], set()
    for item in (raw.get("facts") or [])[: freshness_llm.MAX_FACTS_PER_PAGE * 2]:
        fact = _clean_fact(item, text_norm)
        key = fact and tuple(
            normalize(fact[k]) for k in ("category", "subject", "attribute", "value")
        )
        if fact and key not in seen:
            seen.add(key)
            facts.append(fact)
    expired = [
        cleaned
        for item in (raw.get("expired") or [])[: freshness_llm.MAX_EXPIRED_PER_PAGE * 2]
        if (cleaned := _clean_expired(item, text_norm, today))
    ]
    return {
        "facts": facts[: freshness_llm.MAX_FACTS_PER_PAGE],
        "expired": expired[: freshness_llm.MAX_EXPIRED_PER_PAGE],
    }


def read_page(page_id: int, url: str, known_hash: str, today: date) -> PageReading:
    """Fetch a page and, when its text changed, extract its statements. No database access."""
    try:
        title, text = extract_text(fetch_page(url))
    except PageUnreadable as error:
        return PageReading(page_id, ok=False, error=str(error))
    if len(text) < MIN_TEXT_CHARS:
        return PageReading(page_id, ok=False, error="too little text")
    text_norm = normalize(text)
    content_hash = _digest(EXTRACTION_VERSION, text_norm)
    reading = PageReading(page_id, True, title, text_norm, content_hash)
    if content_hash == known_hash:
        return reading
    try:
        raw = freshness_llm.extract_page(url, title, text, today)
    except freshness_llm.LLMError as error:
        return PageReading(page_id, ok=False, error=str(error))
    reading.extraction = clean_extraction(raw, text_norm, today)
    return reading


# --- starting and stepping a scan ---------------------------------------------------------


def latest_scan(sitemap: Sitemap) -> FreshnessScan | None:
    return FreshnessScan.objects.filter(sitemap=sitemap).order_by("-created_at").first()


def _stalled(scan: FreshnessScan) -> bool:
    return scan.in_progress and scan.updated_at < timezone.now() - STALLED_AFTER


def is_active(scan: FreshnessScan | None) -> bool:
    """Running and still moving. A scan whose step was killed is not shown as running."""
    return bool(scan and scan.in_progress and not _stalled(scan))


def start_scan(sitemap: Sitemap, trigger: str = ScanTrigger.MANUAL) -> FreshnessScan:
    """Queue a scan of ``sitemap``. The caller has already checked the feature gate."""
    if not freshness_llm.configured():
        raise ScanNotStarted("not_configured", "Stale content detection is not set up yet.")
    now = timezone.now()
    with transaction.atomic():
        # Serialise starts per sitemap so two clicks cannot queue two scans.
        Sitemap.objects.select_for_update().filter(pk=sitemap.pk).first()
        previous = latest_scan(sitemap)
        if previous and previous.in_progress:
            if not _stalled(previous):
                raise ScanNotStarted("in_progress", "A scan of this sitemap is already running.")
            previous.status = ScanStatus.FAILED
            previous.message = "The scan stopped responding and was replaced."
            previous.finished_at = now
            previous.save(update_fields=["status", "message", "finished_at", "updated_at"])
        elif (
            previous
            and trigger != ScanTrigger.SCHEDULED
            and previous.created_at > now - MANUAL_COOLDOWN
        ):
            raise ScanNotStarted(
                "too_soon", "This sitemap was scanned a few minutes ago. Try again shortly."
            )
        # Pages never read come first, then the ones read longest ago, so a site larger
        # than the per-scan limit is covered over successive scans.
        pages = Page.objects.filter(sitemap=sitemap, is_active=True, needs_review=True).order_by(
            F("facts_record__checked_at").asc(nulls_first=True), "pk"
        )
        page_ids = list(pages.values_list("pk", flat=True)[: settings.STALE_DETECTION_MAX_PAGES])
        if not page_ids:
            raise ScanNotStarted("no_pages", "This sitemap has no pages to scan yet.")
        scan = FreshnessScan.objects.create(
            profile=sitemap.profile, sitemap=sitemap, trigger=trigger, page_ids=page_ids
        )
    async_task(STEP_TASK, scan.pk, 0, group="Freshness Scan")
    logger.info("Freshness scan queued", scan_id=scan.pk, pages=len(page_ids), trigger=trigger)
    return scan


def run_step(scan_id: int, step: int) -> str:
    """Run step number ``step`` of a scan and queue the next one."""
    claimed = FreshnessScan.objects.filter(
        pk=scan_id, step=step, status__in=[ScanStatus.QUEUED, ScanStatus.RUNNING]
    ).update(step=step + 1, status=ScanStatus.RUNNING, updated_at=timezone.now())
    if not claimed:
        return f"Scan {scan_id} step {step} already handled."
    scan = FreshnessScan.objects.select_related("sitemap", "profile__user").get(pk=scan_id)
    if not scan.started_at:
        scan.started_at = timezone.now()
        scan.save(update_fields=["started_at"])
    try:
        if scan.page_cursor < len(scan.page_ids):
            _read_batch(scan)
        else:
            batches = _compare_batches(scan.sitemap)
            if scan.compare_cursor < len(batches):
                _compare_batch(scan, batches[scan.compare_cursor])
                scan.compare_cursor += 1
                scan.save(update_fields=["compare_cursor", "updated_at"])
            else:
                return _finish(scan)
    except Exception as error:  # noqa: BLE001 - a scan must end in a visible state
        logger.error("Freshness scan failed", scan_id=scan.pk, error_type=type(error).__name__)
        scan.status = ScanStatus.FAILED
        scan.message = "The scan hit an unexpected problem and stopped."
        scan.finished_at = timezone.now()
        scan.save(update_fields=["status", "message", "finished_at", "updated_at"])
        return f"Scan {scan_id} failed."
    async_task(STEP_TASK, scan.pk, step + 1, group="Freshness Scan")
    return f"Scan {scan_id} step {step} done."


def _read_batch(scan: FreshnessScan) -> None:
    today = timezone.now().date()
    batch_ids = scan.page_ids[scan.page_cursor : scan.page_cursor + BATCH_SIZE]
    pages = {page.pk: page for page in Page.objects.filter(pk__in=batch_ids, sitemap=scan.sitemap)}
    known = dict(PageFacts.objects.filter(page_id__in=pages).values_list("page_id", "content_hash"))
    jobs = [(page.pk, page.url, known.get(page.pk, ""), today) for page in pages.values()]
    with ThreadPoolExecutor(max_workers=BATCH_SIZE) as pool:
        readings = list(pool.map(lambda job: read_page(*job), jobs))
    now = timezone.now()
    checked = failed = 0
    for reading in readings:
        page = pages[reading.page_id]
        if not reading.ok:
            failed += 1
            continue
        checked += 1
        if reading.extraction is None:
            record = PageFacts.objects.get(page=page)
            record.checked_at = now
            record.save(update_fields=["checked_at", "updated_at"])
        else:
            record, _created = PageFacts.objects.update_or_create(
                page=page,
                defaults={
                    "content_hash": reading.content_hash,
                    "title": reading.title,
                    "facts": reading.extraction["facts"],
                    "expired": reading.extraction["expired"],
                    "checked_at": now,
                },
            )
        _mark_fixed(scan, page, reading.text_norm, now)
        for item in record.expired:
            _record_finding(
                scan,
                page,
                kind=FindingKind.EXPIRED,
                category="date",
                severity=item.get("severity", FindingSeverity.MEDIUM),
                title=item.get("title") or "Date has passed",
                explanation=item["reason"],
                original_text=item["quote"],
                suggested_text=item.get("suggested_text", ""),
                evidence=[
                    {"url": page.url, "quote": item["quote"], "note": f"Passed on {item['date']}"}
                ],
                fingerprint=_digest("expired", normalize(item["quote"])),
            )
    scan.page_cursor += len(batch_ids)
    scan.pages_checked += checked
    scan.pages_failed += failed + (len(batch_ids) - len(pages))
    scan.save(update_fields=["page_cursor", "pages_checked", "pages_failed", "updated_at"])


def _mark_fixed(scan: FreshnessScan, page: Page, text_norm: str, now) -> None:
    """Close findings whose original words are no longer on the page."""
    waiting = Finding.objects.filter(
        page=page, status__in=[FindingStatus.OPEN, FindingStatus.APPROVED]
    )
    for finding in waiting:
        if normalize(finding.original_text) not in text_norm:
            finding.status = FindingStatus.FIXED
            finding.fixed_at = now
            finding.fixed_detected = True
            finding.save(update_fields=["status", "fixed_at", "fixed_detected", "updated_at"])
            FreshnessScan.objects.filter(pk=scan.pk).update(findings_fixed=F("findings_fixed") + 1)


def _record_finding(scan: FreshnessScan, page: Page, *, fingerprint: str, **fields) -> bool:
    """Create a finding unless the same one was raised before. Returns True when created."""
    now = timezone.now()
    if Finding.objects.filter(page=page, fingerprint=fingerprint).update(last_seen_at=now):
        return False
    try:
        with transaction.atomic():
            Finding.objects.create(
                profile=scan.profile,
                sitemap=scan.sitemap,
                page=page,
                scan=scan,
                fingerprint=fingerprint,
                last_seen_at=now,
                **fields,
            )
    except IntegrityError:
        return False
    FreshnessScan.objects.filter(pk=scan.pk).update(findings_new=F("findings_new") + 1)
    return True


# --- comparing statements across pages ----------------------------------------------------


@dataclass
class Statement:
    """One distinct statement and every page that makes it."""

    category: str
    subject: str
    attribute: str
    value: str
    quotes: dict  # page id -> quote on that page

    @property
    def first_page(self) -> int:
        return next(iter(self.quotes))


def _statements(sitemap: Sitemap) -> tuple[list[Statement], dict[int, Page]]:
    fresh_since = timezone.now() - timedelta(days=FACT_TTL_DAYS)
    records = (
        PageFacts.objects.filter(
            page__sitemap=sitemap, page__is_active=True, checked_at__gte=fresh_since
        )
        .select_related("page")
        .order_by("page_id")
    )
    merged: dict[tuple, Statement] = {}
    pages: dict[int, Page] = {}
    for record in records:
        pages[record.page_id] = record.page
        for fact in record.facts:
            key = (
                fact["category"],
                normalize(fact["subject"]),
                normalize(fact["attribute"]),
                normalize(fact["value"]),
            )
            statement = merged.get(key)
            if not statement:
                statement = merged[key] = Statement(
                    fact["category"], fact["subject"], fact["attribute"], fact["value"], {}
                )
            statement.quotes.setdefault(record.page_id, fact["quote"])
    return list(merged.values()), pages


def _compare_batches(sitemap: Sitemap) -> list[list[Statement]]:
    """Every statement of the sitemap in a stable order, in batches the model can hold.

    Statements are not split by category: the model labels the same fact differently from
    page to page (a trial length was seen as "number", "availability" and "other"), and a
    batch needs every page that agrees to judge which side of a conflict is the odd one.
    Sorting by subject keeps related statements together when a large site needs batches.
    """
    statements, _pages = _statements(sitemap)
    if len(statements) < 2:
        return []
    statements.sort(
        key=lambda s: (normalize(s.subject), normalize(s.attribute), s.category, s.first_page)
    )
    return [
        statements[start : start + MAX_COMPARE_FACTS]
        for start in range(0, len(statements), MAX_COMPARE_FACTS)
    ]


def _path(url: str) -> str:
    parts = urlsplit(url)
    return (parts.path or "/") + (f"?{parts.query}" if parts.query else "")


def _compare_batch(scan: FreshnessScan, batch: list[Statement]) -> None:
    pages = {
        page.pk: page
        for page in Page.objects.filter(sitemap=scan.sitemap).select_related("facts_record")
    }
    lines = []
    for number, statement in enumerate(batch, start=1):
        page = pages.get(statement.first_page)
        if not page:
            continue
        others = len(statement.quotes) - 1
        title = getattr(getattr(page, "facts_record", None), "title", "")
        lines.append(
            f"[{number}] page: {_path(page.url)} ({title[:80]}) | "
            f"category: {statement.category} | subject: {statement.subject} | "
            f"attribute: {statement.attribute} | value: {statement.value} | "
            f'quote: "{statement.quotes[statement.first_page]}"'
            + (f" | same statement on {others} other page(s)" if others else "")
        )
    try:
        result = freshness_llm.compare_facts(lines)
    except freshness_llm.LLMError as error:
        # One unreadable batch should not discard the rest of the scan.
        logger.warning("Freshness comparison skipped", scan_id=scan.pk, error=str(error))
        return
    for item in (result.get("contradictions") or [])[:50]:
        if isinstance(item, dict):
            _record_contradiction(scan, batch, pages, item)


def _record_contradiction(scan, batch: list[Statement], pages: dict, item: dict) -> None:
    try:
        wrong, correct = batch[int(item["wrong"]) - 1], batch[int(item["correct"]) - 1]
        confidence = float(item.get("confidence", 0))
    except (LookupError, TypeError, ValueError):
        return
    if int(item["wrong"]) < 1 or int(item["correct"]) < 1 or wrong is correct:
        return
    title = str(item.get("title") or "").strip()[:200]
    explanation = str(item.get("explanation") or "").strip()[:1000]
    if (
        confidence < MIN_CONFIDENCE
        or not title
        or not explanation
        or normalize(wrong.value) == normalize(correct.value)
    ):
        return
    # A page that makes both statements is not evidence against itself.
    affected = [page_id for page_id in wrong.quotes if page_id not in correct.quotes]
    proof_page = pages.get(next((p for p in correct.quotes if p not in wrong.quotes), None))
    if not affected or not proof_page:
        return
    proof_quote = correct.quotes[proof_page.pk]
    wrong_quotes = {normalize(quote) for quote in wrong.quotes.values()}
    # The same disagreement already raised from the other side: do not raise it twice.
    for earlier in Finding.objects.filter(
        page_id__in=correct.quotes, kind=FindingKind.CONTRADICTION
    ):
        said = normalize(earlier.original_text) == normalize(correct.quotes[earlier.page_id])
        against = {normalize(entry.get("quote", "")) for entry in earlier.evidence}
        if said and against & wrong_quotes:
            return
    severity = item.get("severity")
    suggested = str(item.get("suggested_text") or "").strip()[:400]
    # When the right value is a literal string on the evidence page (a price, an address),
    # a rewrite that does not contain it is a slip of the model: offer no rewrite instead.
    literal = normalize(correct.value)
    if literal in normalize(proof_quote) and literal not in normalize(suggested):
        suggested = ""
    model_quote = normalize(wrong.quotes[wrong.first_page])
    evidence = [
        {
            "url": proof_page.url,
            "quote": proof_quote,
            "note": f"{correct.subject}: {correct.attribute} is {correct.value}",
        }
    ]
    for page_id in affected[:MAX_PAGES_PER_CONTRADICTION]:
        page = pages.get(page_id)
        if not page:
            continue
        quote = wrong.quotes[page_id]
        _record_finding(
            scan,
            page,
            kind=FindingKind.CONTRADICTION,
            category=wrong.category,
            severity=severity if severity in freshness_llm.SEVERITIES else FindingSeverity.MEDIUM,
            title=title,
            explanation=explanation,
            original_text=quote,
            # The rewrite was written for one page's wording; only offer it where it fits.
            suggested_text=suggested if normalize(quote) == model_quote else "",
            evidence=evidence,
            # Built from the two quotes, which are real page text, not from the model's
            # wording of the values: one sentence against one sentence is one finding.
            fingerprint=_digest(
                "contradiction", *sorted([normalize(quote), normalize(proof_quote)])
            ),
        )


def _finish(scan: FreshnessScan) -> str:
    scan.refresh_from_db()
    scan.status = ScanStatus.SUCCEEDED if scan.pages_checked else ScanStatus.FAILED
    scan.finished_at = timezone.now()
    if not scan.pages_checked:
        scan.message = "None of the pages could be read."
    elif scan.pages_failed:
        scan.message = f"{scan.pages_failed} page(s) could not be read and were skipped."
    scan.save(update_fields=["status", "finished_at", "message", "updated_at"])
    logger.info(
        "Freshness scan finished",
        scan_id=scan.pk,
        status=scan.status,
        pages_checked=scan.pages_checked,
        pages_failed=scan.pages_failed,
        findings_new=scan.findings_new,
    )
    if (
        scan.status == ScanStatus.SUCCEEDED
        and scan.trigger == ScanTrigger.SCHEDULED
        and scan.findings_new
    ):
        async_task("core.tasks.send_findings_email", scan.pk, group="Findings Email")
    return f"Scan {scan.pk} finished: {scan.findings_new} new finding(s)."


# --- decisions ----------------------------------------------------------------------------


def decide(finding: Finding, decision: str, note: str = "") -> Finding:
    """Record a person's (or their agent's) decision. ``decision``: approve, dismiss, reopen."""
    finding.status = {
        "approve": FindingStatus.APPROVED,
        "dismiss": FindingStatus.DISMISSED,
        "reopen": FindingStatus.OPEN,
    }[decision]
    finding.decided_at = None if decision == "reopen" else timezone.now()
    finding.decision_note = note.strip()[:2000]
    finding.fixed_at, finding.fixed_detected = None, False
    finding.save(
        update_fields=[
            "status", "decided_at", "decision_note", "fixed_at", "fixed_detected", "updated_at"
        ]
    )  # fmt: skip
    return finding


def mark_fixed(finding: Finding) -> Finding:
    finding.status = FindingStatus.FIXED
    finding.fixed_at = timezone.now()
    finding.fixed_detected = False
    finding.save(update_fields=["status", "fixed_at", "fixed_detected", "updated_at"])
    return finding
