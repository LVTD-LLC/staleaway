"""Stale content detection: staff-only access, the scan pipeline and its guards."""
import json
from datetime import date, timedelta
from unittest.mock import patch

import pytest
from django.urls import reverse
from django.utils import timezone

from core import freshness, freshness_llm, mcp, services, tasks
from core.choices import FindingStatus, ScanStatus, ScanTrigger
from core.models import ApiToken, Finding, FreshnessScan, Page, PageFacts, Sitemap
from core.sitemap_finder import FinderInputError

pytestmark = pytest.mark.django_db

PRICING = "https://acme.example/pricing"
COMPARE = "https://acme.example/blog/acme-vs-others"
HOME = "https://acme.example/"
FILLER = " Acme helps small teams keep their invoices in order with less manual work." * 4

TEXTS = {
    PRICING: "Pricing. The Pro plan costs $29 per month, billed monthly. Email help@acme.example." + FILLER,
    COMPARE: "Acme vs others. Acme Pro is only $19 per month, cheaper than the rest." + FILLER,
    HOME: "Welcome to Acme. Our Black Friday sale runs until 30 November 2025, so hurry." + FILLER,
}
EXTRACTIONS = {
    PRICING: {
        "facts": [
            {"category": "price", "subject": "Pro plan", "attribute": "monthly price",
             "value": "$29/month", "quote": "The Pro plan costs $29 per month"},
            # Not on the page: must be dropped.
            {"category": "price", "subject": "Team plan", "attribute": "monthly price",
             "value": "$99/month", "quote": "The Team plan costs $99 per month"},
        ],
        "expired": [],
    },
    COMPARE: {
        "facts": [
            {"category": "price", "subject": "Pro plan", "attribute": "monthly price",
             "value": "$19/month", "quote": "Acme Pro is only $19 per month"},
        ],
        "expired": [],
    },
    HOME: {
        "facts": [],
        "expired": [
            {"quote": "Our Black Friday sale runs until 30 November 2025", "date": "2025-11-30",
             "title": "Black Friday sale has ended", "reason": "The sale ended on 30 November 2025.", "suggested_text": "", "severity": "high"},
            # A date that has not passed is not a finding.
            {"quote": "Welcome to Acme", "date": "2999-01-01", "reason": "x",
             "suggested_text": "", "severity": "low"},
        ],
    },
}  # fmt: skip


@pytest.fixture(autouse=True)
def first_account(django_user_model):
    """User 1 is made a superuser by a signal; keep the test accounts ordinary."""
    return django_user_model.objects.create_user("owner", "owner@example.com")


@pytest.fixture(autouse=True)
def configured(settings):
    settings.STALE_DETECTION_API_KEY = "test-key"
    settings.STALE_DETECTION_AUDIENCE = "staff"


@pytest.fixture
def staff(user):
    user.is_staff = True
    user.save(update_fields=["is_staff"])
    return user


@pytest.fixture
def site(profile):
    sitemap = Sitemap.objects.create(profile=profile, sitemap_url="https://acme.example/sitemap.xml")
    pages = {
        url: Page.objects.create(profile=profile, sitemap=sitemap, url=url) for url in TEXTS
    }
    return sitemap, pages


@pytest.fixture
def model(monkeypatch):
    """Replace the network: page fetches and both model calls. Records what was asked."""
    calls = {"extract": [], "compare": [], "texts": dict(TEXTS), "contradictions": None}

    def fetch(url, **kwargs):
        if url not in calls["texts"]:
            raise freshness.PageUnreadable("HTTP 404")
        return f"<html><head><title>T</title></head><body><p>{calls['texts'][url]}</p></body></html>"

    def extract(url, title, text, today):
        calls["extract"].append(url)
        return EXTRACTIONS.get(url, {"facts": [], "expired": []})

    def compare(lines):
        calls["compare"].append(lines)
        if calls["contradictions"] is not None:
            return {"contradictions": calls["contradictions"]}
        wrong = next(i for i, line in enumerate(lines, 1) if "$19/month" in line)
        correct = next(i for i, line in enumerate(lines, 1) if "$29/month" in line)
        return {
            "contradictions": [
                {"wrong": wrong, "correct": correct, "title": "Pro plan price differs",
                 "explanation": "The comparison article says $19; the pricing page says $29.",
                 "suggested_text": "Acme Pro is only $29 per month", "severity": "high",
                 "confidence": 0.95}
            ]
        }  # fmt: skip

    monkeypatch.setattr(freshness, "fetch_page", fetch)
    monkeypatch.setattr(freshness_llm, "extract_page", extract)
    monkeypatch.setattr(freshness_llm, "compare_facts", compare)
    return calls


def run(scan):
    for step in range(50):
        freshness.run_step(scan.pk, step)
        scan.refresh_from_db()
        if not scan.in_progress:
            return scan
    raise AssertionError("scan did not finish")


def scan_now(sitemap, trigger=ScanTrigger.SCHEDULED):
    return run(freshness.start_scan(sitemap, trigger))


# --- who can see it -----------------------------------------------------------------------


def _token(profile):
    return ApiToken.issue(profile, "agent")[1]


def _mcp(client, token, method, params=None):
    message = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    return client.post(
        "/mcp/", json.dumps(message), content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {token}",
    ).json()  # fmt: skip


def test_ordinary_accounts_see_no_trace_of_the_feature(auth_client, client, profile, site, model):
    sitemap, _pages = site
    assert auth_client.get(reverse("findings")).status_code == 404
    assert auth_client.post(reverse("start_freshness_scan", args=[sitemap.pk])).status_code == 404
    assert b"Findings" not in auth_client.get(reverse("home")).content
    assert not FreshnessScan.objects.exists()

    token = _token(profile)
    auth = {"HTTP_AUTHORIZATION": f"Bearer {token}"}
    for method, path in [
        ("get", "/api/v1/findings"),
        ("get", "/api/v1/findings/1"),
        ("post", "/api/v1/findings/1/decision"),
        ("post", "/api/v1/findings/1/fixed"),
        ("post", f"/api/v1/sitemaps/{sitemap.pk}/freshness-scan"),
        ("get", f"/api/v1/sitemaps/{sitemap.pk}/freshness-scan"),
        ("delete", "/api/v1/findings"),
    ]:
        response = getattr(client, method)(path, **auth)
        assert response.status_code == 404, path
    assert not FreshnessScan.objects.exists()

    listed = {tool["name"] for tool in _mcp(client, token, "tools/list")["result"]["tools"]}
    assert listed == {tool.name for tool in services.TOOLS}
    reply = _mcp(client, token, "tools/call", {"name": "list_findings", "arguments": {}})
    assert reply["error"]["message"] == "Unknown tool: list_findings"
    assert "finding" not in _mcp(client, token, "initialize")["result"]["instructions"].lower()

    # Public reference material stays as it was.
    document = json.dumps(client.get("/api/v1/openapi.json").json())
    docs = client.get(reverse("api_docs")).content.decode()
    for tool in services.PREVIEW_TOOLS:
        assert tool.name not in document and tool.name not in docs
    assert "finding" not in document.lower()


def test_scheduled_scans_and_emails_only_reach_staff(
    profile, site, model, django_user_model, mailoutbox
):
    sitemap, _pages = site
    assert tasks.schedule_freshness_scans() == "Started 0 freshness scan(s)."
    # Even a scan that somehow exists for an ordinary account sends nothing.
    scan = scan_now(sitemap)
    assert scan.findings_new == 2
    assert tasks.send_findings_email(scan.pk).startswith("Stale content detection is not available")
    assert not mailoutbox

    insider = django_user_model.objects.create_user("staffer", "staffer@example.com", is_staff=True)
    theirs = Sitemap.objects.create(profile=insider.profile, sitemap_url="https://acme.example/s.xml")
    Page.objects.create(profile=insider.profile, sitemap=theirs, url=PRICING)
    assert tasks.schedule_freshness_scans() == "Started 1 freshness scan(s)."
    assert FreshnessScan.objects.get(status=ScanStatus.QUEUED).sitemap == theirs
    # Already queued today: the next run starts nothing new.
    assert tasks.schedule_freshness_scans() == "Started 0 freshness scan(s)."


def test_audience_all_releases_it_to_accounts_with_access(auth_client, profile, settings, site):
    settings.STALE_DETECTION_AUDIENCE = "all"
    assert auth_client.get(reverse("findings")).status_code == 200
    names = {tool.name for tool in services.tools_for(profile)}
    assert "list_findings" in names
    profile.trial_ends_at = timezone.now() - timedelta(days=1)
    profile.save(update_fields=["trial_ends_at"])
    assert "list_findings" not in {tool.name for tool in services.tools_for(profile)}


def test_nothing_runs_without_a_model_key(staff, profile, site, settings, client):
    settings.STALE_DETECTION_API_KEY = ""
    sitemap, _pages = site
    with pytest.raises(freshness.ScanNotStarted) as error:
        freshness.start_scan(sitemap)
    assert error.value.code == "not_configured"
    assert tasks.schedule_freshness_scans() == "Stale content detection is not configured."
    client.force_login(staff)
    page = client.get(reverse("findings")).content.decode()
    assert "Scans are off" in page and "disabled" in page


# --- the scan -----------------------------------------------------------------------------


def test_scan_finds_contradiction_and_passed_date_with_verified_quotes(staff, site, model):
    sitemap, pages = site
    scan = scan_now(sitemap)
    assert scan.status == ScanStatus.SUCCEEDED
    assert (scan.pages_checked, scan.pages_failed, scan.findings_new) == (3, 0, 2)

    # The invented Team plan quote never reached the comparison.
    assert len(PageFacts.objects.get(page=pages[PRICING]).facts) == 1
    assert not any("Team plan" in line for batch in model["compare"] for line in batch)

    price = Finding.objects.get(kind="contradiction")
    assert price.page == pages[COMPARE] and price.severity == "high"
    assert price.original_text == "Acme Pro is only $19 per month"
    assert price.suggested_text == "Acme Pro is only $29 per month"
    assert price.evidence[0]["url"] == PRICING
    assert price.evidence[0]["quote"] == "The Pro plan costs $29 per month"
    assert len(model["compare"]) == 1, "one comparison holds every statement of a small site"

    sale = Finding.objects.get(kind="expired")
    assert sale.page == pages[HOME]
    assert sale.original_text == "Our Black Friday sale runs until 30 November 2025"
    assert sale.title == "Black Friday sale has ended" and sale.severity == "high"
    assert Finding.objects.count() == 2


def test_rescan_reuses_unchanged_pages_and_never_repeats_or_reraises(staff, site, model):
    sitemap, pages = site
    scan_now(sitemap)
    assert len(model["extract"]) == 3
    dismissed = Finding.objects.get(kind="expired")
    freshness.decide(dismissed, "dismiss", "The sale banner is intentional.")

    second = scan_now(sitemap)
    assert len(model["extract"]) == 3, "unchanged pages are not sent to the model again"
    assert second.findings_new == 0 and Finding.objects.count() == 2
    dismissed.refresh_from_db()
    assert dismissed.status == FindingStatus.DISMISSED

    # The model naming the other page as the wrong one is the same disagreement.
    model["contradictions"] = [
        {"wrong": 1, "correct": 2, "title": "Pro plan price differs", "explanation": "Flipped.",
         "suggested_text": "", "severity": "high", "confidence": 0.9}
    ]  # fmt: skip
    third = scan_now(sitemap)
    assert third.findings_new == 0 and Finding.objects.count() == 2

    # Two reports about the same pair of sentences are one finding.
    Finding.objects.filter(kind="contradiction").delete()
    report = {"wrong": 2, "correct": 1, "title": "Price differs", "explanation": "They differ.",
              "suggested_text": "", "severity": "high", "confidence": 0.9}  # fmt: skip
    model["contradictions"] = [report, {**report, "title": "Price differs again"}]
    fourth = scan_now(sitemap)
    assert fourth.findings_new == 1 and Finding.objects.filter(kind="contradiction").count() == 1


def test_correcting_the_page_marks_the_finding_fixed(staff, site, model):
    sitemap, pages = site
    scan_now(sitemap)
    price = Finding.objects.get(kind="contradiction")
    freshness.decide(price, "approve")
    model["texts"][COMPARE] = TEXTS[COMPARE].replace("$19", "$29")
    EXTRACTIONS_FIXED = {
        "facts": [
            {"category": "price", "subject": "Pro plan", "attribute": "monthly price",
             "value": "$29/month", "quote": "Acme Pro is only $29 per month"}
        ],
        "expired": [],
    }  # fmt: skip
    with patch.dict(EXTRACTIONS, {COMPARE: EXTRACTIONS_FIXED}):
        scan = scan_now(sitemap)
    price.refresh_from_db()
    assert price.status == FindingStatus.FIXED and price.fixed_detected
    assert scan.findings_fixed == 1 and scan.findings_new == 0
    assert Finding.objects.get(kind="expired").status == FindingStatus.OPEN


@pytest.mark.parametrize(
    "change",
    [
        {"confidence": 0.4},
        {"wrong": 1, "correct": 1},
        {"wrong": 99},
        {"wrong": 0},
        {"title": ""},
        {"confidence": "high"},
    ],
)
def test_doubtful_or_malformed_contradictions_are_dropped(staff, site, model, change):
    sitemap, _pages = site
    item = {"wrong": 1, "correct": 2, "title": "Price differs", "explanation": "They differ.",
            "suggested_text": "", "severity": "urgent", "confidence": 0.9}  # fmt: skip
    model["contradictions"] = [{**item, **change}, "not an object"]
    scan_now(sitemap)
    assert not Finding.objects.filter(kind="contradiction").exists()


def test_unknown_severity_falls_back_and_same_page_statements_do_not_conflict(staff, site, model):
    sitemap, pages = site
    model["contradictions"] = [
        {"wrong": 1, "correct": 2, "title": "Price differs", "explanation": "They differ.",
         "suggested_text": "", "severity": "urgent", "confidence": 0.9}
    ]  # fmt: skip
    scan_now(sitemap)
    assert Finding.objects.get(kind="contradiction").severity == "medium"

    Finding.objects.all().delete()
    PageFacts.objects.all().delete()
    both = dict(EXTRACTIONS[PRICING])
    both["facts"] = [
        both["facts"][0],
        {"category": "price", "subject": "Pro plan", "attribute": "monthly price",
         "value": "$19/month", "quote": "billed monthly. Email help@acme.example"},
    ]  # fmt: skip
    with patch.dict(EXTRACTIONS, {PRICING: both, COMPARE: {"facts": [], "expired": []}}):
        model["texts"][PRICING] += " changed"
        model["texts"][COMPARE] += " changed"
        scan_now(sitemap)
    assert not Finding.objects.filter(kind="contradiction").exists()


def test_rewrite_that_misses_the_literal_right_value_is_not_offered(staff, site, model):
    sitemap, _pages = site
    literal = {
        "facts": [
            {"category": "price", "subject": "Pro plan", "attribute": "monthly price",
             "value": "$29 per month", "quote": "The Pro plan costs $29 per month"}
        ],
        "expired": [],
    }  # fmt: skip
    model["contradictions"] = [
        {"wrong": 2, "correct": 1, "title": "Price differs", "explanation": "They differ.",
         "suggested_text": "Acme Pro is only $39 per month", "severity": "high", "confidence": 0.9}
    ]  # fmt: skip
    with patch.dict(EXTRACTIONS, {PRICING: literal}):
        scan_now(sitemap)
    finding = Finding.objects.get(kind="contradiction")
    assert finding.original_text == "Acme Pro is only $19 per month"
    assert finding.suggested_text == ""


def test_unreadable_pages_are_counted_and_model_failure_does_not_lose_the_scan(
    staff, site, model, monkeypatch
):
    sitemap, pages = site
    del model["texts"][HOME]

    def broken(lines):
        raise freshness_llm.LLMError("HTTP 500")

    monkeypatch.setattr(freshness_llm, "compare_facts", broken)
    scan = scan_now(sitemap)
    assert scan.status == ScanStatus.SUCCEEDED
    assert (scan.pages_checked, scan.pages_failed) == (2, 1)
    assert "1 page(s) could not be read" in scan.message

    model["texts"].clear()
    failed = scan_now(sitemap)
    assert failed.status == ScanStatus.FAILED and failed.message == "None of the pages could be read."


def test_steps_run_once_and_scans_do_not_overlap(staff, site, model):
    sitemap, _pages = site
    scan = freshness.start_scan(sitemap)
    with pytest.raises(freshness.ScanNotStarted) as error:
        freshness.start_scan(sitemap)
    assert error.value.code == "in_progress"

    freshness.run_step(scan.pk, 0)
    assert freshness.run_step(scan.pk, 0).endswith("already handled.")
    assert len(model["extract"]) == 3
    run(scan)

    with pytest.raises(freshness.ScanNotStarted) as error:
        freshness.start_scan(sitemap)
    assert error.value.code == "too_soon"

    # A scan that stopped moving is replaced rather than blocking the sitemap for ever.
    stuck = freshness.start_scan(sitemap, ScanTrigger.SCHEDULED)
    FreshnessScan.objects.filter(pk=stuck.pk).update(
        updated_at=timezone.now() - freshness.STALLED_AFTER - timedelta(minutes=1)
    )
    assert not freshness.is_active(FreshnessScan.objects.get(pk=stuck.pk))
    replacement = freshness.start_scan(sitemap, ScanTrigger.SCHEDULED)
    assert freshness.is_active(replacement)
    stuck.refresh_from_db()
    assert stuck.status == ScanStatus.FAILED and replacement.pk != stuck.pk
    assert freshness.run_step(stuck.pk, 0).endswith("already handled.")


def test_page_limit_prefers_pages_never_read(staff, site, model, settings):
    sitemap, pages = site
    settings.STALE_DETECTION_MAX_PAGES = 2
    first = scan_now(sitemap)
    second = scan_now(sitemap)
    assert len(first.page_ids) == 2
    assert set(pages[url].pk for url in TEXTS) - set(first.page_ids) <= set(second.page_ids)
    empty = Sitemap.objects.create(profile=sitemap.profile, sitemap_url="https://acme.example/e.xml")
    with pytest.raises(freshness.ScanNotStarted) as error:
        freshness.start_scan(empty)
    assert error.value.code == "no_pages"


def test_clean_extraction_keeps_only_grounded_items():
    text = freshness.normalize("Support is open 9am\u20135pm. Email “help@acme.example” any time.")
    raw = {
        "facts": [
            {"category": "contact", "subject": "Support", "attribute": "email",
             "value": "help@acme.example", "quote": 'Email "help@acme.example" any time'},
            {"category": "contact", "subject": "Support", "attribute": "email",
             "value": "help@acme.example", "quote": 'Email "help@acme.example" any time'},
            {"category": "weather", "subject": "a", "attribute": "b", "value": "c",
             "quote": "Support is open 9am-5pm"},
            {"category": "other", "subject": "", "attribute": "b", "value": "c",
             "quote": "Support is open 9am-5pm"},
            {"category": "other", "subject": "a", "attribute": "b", "value": "c", "quote": "open"},
            "junk",
        ],
        "expired": [
            {"quote": "Support is open 9am-5pm", "date": "not a date", "reason": "r"},
            {"quote": "Support is open 9am-5pm", "date": "2020-01-01", "reason": ""},
            {"quote": "Support is open 9am-5pm", "date": "2020-01-01", "reason": "Passed.",
             "severity": "catastrophic"},
        ],
    }  # fmt: skip
    cleaned = freshness.clean_extraction(raw, text, date(2026, 12, 24))
    assert [fact["value"] for fact in cleaned["facts"]] == ["help@acme.example"]
    assert cleaned["expired"] == [
        {"quote": "Support is open 9am-5pm", "date": "2020-01-01", "title": "Date has passed",
         "reason": "Passed.", "suggested_text": "", "severity": "medium"}
    ]  # fmt: skip


# --- fetching -----------------------------------------------------------------------------


def test_fetch_page_follows_same_site_redirects_only():
    seen = []

    def fetcher(host, address, path, max_bytes, deadline, accept=""):
        seen.append((host, path))
        if path == "/old":
            return 301, {"Location": "https://www.acme.example/new"}, b""
        if path == "/away":
            return 302, {"Location": "https://elsewhere.example/"}, b""
        if path == "/pdf":
            return 200, {"Content-Type": "application/pdf"}, b"%PDF"
        if path == "/gone":
            return 404, {}, b""
        return 200, {"Content-Type": "text/html; charset=utf-8"}, b"<p>hello</p>"

    kwargs = {"resolver": lambda host: "93.184.216.34", "page_fetcher": fetcher}
    assert freshness.fetch_page("http://acme.example/old", **kwargs) == "<p>hello</p>"
    assert seen == [("acme.example", "/old"), ("www.acme.example", "/new")]
    for path in ("/away", "/pdf", "/gone"):
        with pytest.raises(freshness.PageUnreadable):
            freshness.fetch_page(f"https://acme.example{path}", **kwargs)


def test_fetch_page_refuses_addresses_that_are_not_public():
    def private(host):
        raise FinderInputError("That domain does not point to a public internet address.")

    def fetcher(*args, **kwargs):
        raise AssertionError("must not connect")

    for url in ("https://intranet.example/", "https://10.0.0.5/admin", "https://localhost/"):
        with pytest.raises(freshness.PageUnreadable):
            freshness.fetch_page(url, resolver=private, page_fetcher=fetcher)


def test_extract_text_drops_markup_that_is_not_content():
    title, text = freshness.extract_text(
        "<html><head><title> Pricing </title><style>p{}</style></head><body>"
        "<script>var price = 5</script><p>Pro costs&nbsp;$29</p><noscript>x</noscript></body></html>"
    )
    assert title == "Pricing" and text == "Pro costs $29"


# --- model client -------------------------------------------------------------------------


def test_model_client_sends_schema_and_reports_failures(settings):
    class Reply:
        status_code = 200

        def __init__(self, content):
            self.content = content

        def json(self):
            return {"choices": [{"message": {"content": self.content}}]}

    with patch.object(freshness_llm.requests, "post", return_value=Reply('```json\n{"facts": []}\n```')) as post:
        assert freshness_llm.extract_page("https://a.example/", "T", "text", date(2026, 1, 1)) == {"facts": []}
    sent = post.call_args.kwargs
    assert sent["headers"]["Authorization"] == "Bearer test-key"
    assert sent["json"]["response_format"]["json_schema"]["strict"] is True
    assert sent["timeout"] == freshness_llm.EXTRACT_TIMEOUT
    assert "2026-01-01" in sent["json"]["messages"][1]["content"]

    for reply in (Reply("not json"), Reply("[1]")):
        with patch.object(freshness_llm.requests, "post", return_value=reply):
            with pytest.raises(freshness_llm.LLMError):
                freshness_llm.compare_facts(["[1] x"])
    bad = Reply("{}")
    bad.status_code = 429
    with patch.object(freshness_llm.requests, "post", return_value=bad):
        with pytest.raises(freshness_llm.LLMError, match="HTTP 429"):
            freshness_llm.compare_facts(["[1] x"])
    settings.STALE_DETECTION_API_KEY = ""
    with pytest.raises(freshness_llm.LLMError):
        freshness_llm.compare_facts(["[1] x"])


# --- reviewing ----------------------------------------------------------------------------


def test_staff_review_findings_in_the_app(client, staff, site, model):
    sitemap, pages = site
    client.force_login(staff)
    assert b'href="/findings"' in client.get(reverse("home")).content
    response = client.post(reverse("start_freshness_scan", args=[sitemap.pk]))
    assert response["Location"] == reverse("findings")
    scan = FreshnessScan.objects.get()
    assert scan.trigger == ScanTrigger.MANUAL
    assert 'http-equiv="refresh"' in client.get(reverse("findings")).content.decode()
    run(scan)

    page = client.get(reverse("findings")).content.decode()
    assert "Staff preview" in page and "2 possibly outdated facts" in page
    assert "Acme Pro is only $19 per month" in page and "Acme Pro is only $29 per month" in page
    assert "The Pro plan costs $29 per month" in page and 'http-equiv="refresh"' not in page

    price = Finding.objects.get(kind="contradiction")
    sale = Finding.objects.get(kind="expired")
    url = reverse("decide_finding", args=[price.pk])
    assert client.post(url, {"decision": "approve"})["Location"] == reverse("findings")
    assert client.post(reverse("decide_finding", args=[sale.pk]), {"decision": "dismiss"}).status_code == 302
    price.refresh_from_db()
    sale.refresh_from_db()
    assert (price.status, sale.status) == (FindingStatus.APPROVED, FindingStatus.DISMISSED)
    assert price.decided_at

    approved = client.get(reverse("findings") + "?show=approved").content.decode()
    assert "Mark fixed" in approved and "Black Friday" not in approved
    back = client.post(url, {"decision": "fixed", "show": "approved", "sitemap": str(sitemap.pk)})
    assert back["Location"] == f"/findings?show=approved&sitemap={sitemap.pk}"
    price.refresh_from_db()
    assert price.status == FindingStatus.FIXED and not price.fixed_detected

    # Dismissed findings cannot be marked fixed by accident, and junk is rejected.
    client.post(reverse("decide_finding", args=[sale.pk]), {"decision": "fixed"})
    sale.refresh_from_db()
    assert sale.status == FindingStatus.DISMISSED
    assert client.post(url, {"decision": "publish"}).status_code == 400
    assert client.get(url).status_code == 405
    assert client.get(reverse("findings") + "?show=nonsense&sitemap=abc").status_code == 200


def test_findings_belong_to_one_account(client, staff, site, model, django_user_model):
    sitemap, _pages = site
    scan_now(sitemap)
    finding = Finding.objects.first()
    other = django_user_model.objects.create_user("rival", "rival@example.com", is_staff=True)
    client.force_login(other)
    assert finding.title not in client.get(reverse("findings")).content.decode()
    assert client.post(reverse("decide_finding", args=[finding.pk]), {"decision": "dismiss"}).status_code == 404
    assert client.post(reverse("start_freshness_scan", args=[sitemap.pk])).status_code == 404
    token = _token(other.profile)
    auth = {"HTTP_AUTHORIZATION": f"Bearer {token}"}
    assert client.get("/api/v1/findings", **auth).json()["total"] == 0
    assert client.get(f"/api/v1/findings/{finding.pk}", **auth).status_code == 404
    assert client.post(f"/api/v1/findings/{finding.pk}/fixed", **auth).status_code == 404
    assert client.get(f"/api/v1/findings?sitemap_id={sitemap.pk}", **auth).status_code == 404
    assert client.post(f"/api/v1/sitemaps/{sitemap.pk}/freshness-scan", **auth).status_code == 404
    finding.refresh_from_db()
    assert finding.status == FindingStatus.OPEN


def test_staff_agents_work_findings_through_api_and_mcp(client, staff, profile, site, model):
    sitemap, pages = site
    token = _token(profile)
    auth = {"HTTP_AUTHORIZATION": f"Bearer {token}"}
    names = {tool["name"] for tool in _mcp(client, token, "tools/list")["result"]["tools"]}
    assert names == {tool.name for tool in services.ALL_TOOLS}
    assert "list_findings" in _mcp(client, token, "initialize")["result"]["instructions"]
    assert set(mcp.tool_definitions()[0]) >= {"name", "inputSchema"}

    assert client.get(f"/api/v1/sitemaps/{sitemap.pk}/freshness-scan", **auth).status_code == 404
    started = client.post(f"/api/v1/sitemaps/{sitemap.pk}/freshness-scan", **auth)
    assert started.status_code == 201 and started.json()["status"] == "queued"
    again = client.post(f"/api/v1/sitemaps/{sitemap.pk}/freshness-scan", **auth)
    assert again.status_code == 409 and again.json()["error"]["code"] == "in_progress"
    scan = FreshnessScan.objects.get()
    assert scan.trigger == ScanTrigger.API
    run(scan)
    latest = client.get(f"/api/v1/sitemaps/{sitemap.pk}/freshness-scan", **auth).json()
    assert latest["status"] == "succeeded" and latest["findings_new"] == 2 and latest["pages_total"] == 3

    listed = client.get("/api/v1/findings", **auth).json()
    assert listed["total"] == 2
    price = next(item for item in listed["findings"] if item["kind"] == "contradiction")
    assert price["page_url"] == COMPARE and price["evidence"][0]["url"] == PRICING
    assert price["original_text"] and price["suggested_text"]

    result = _mcp(client, token, "tools/call", {
        "name": "decide_finding",
        "arguments": {"finding_id": price["id"], "decision": "approve", "note": "Rasul agreed."},
    })["result"]  # fmt: skip
    assert result["isError"] is False and result["structuredContent"]["status"] == "approved"
    assert client.get("/api/v1/findings?status=approved", **auth).json()["total"] == 1
    bad = client.post(
        f"/api/v1/findings/{price['id']}/decision", json.dumps({"decision": "publish"}),
        content_type="application/json", **auth,
    )  # fmt: skip
    assert bad.status_code == 422
    fixed = client.post(f"/api/v1/findings/{price['id']}/fixed", **auth).json()
    assert fixed["status"] == "fixed" and fixed["fixed_at"]

    sale = next(item for item in listed["findings"] if item["kind"] == "expired")
    client.post(
        f"/api/v1/findings/{sale['id']}/decision", json.dumps({"decision": "dismiss"}),
        content_type="application/json", **auth,
    )  # fmt: skip
    refused = client.post(f"/api/v1/findings/{sale['id']}/fixed", **auth)
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "dismissed"
    assert client.get("/api/v1/findings?status=all", **auth).json()["total"] == 2
    one = client.get(f"/api/v1/findings/{sale['id']}", **auth).json()
    assert one["status"] == "dismissed" and one["url"].endswith(f"#finding-{sale['id']}")


def test_findings_email_goes_out_once_for_a_scheduled_scan(staff, profile, site, model, mailoutbox, settings):
    settings.SITE_URL = "https://staleaway.com"
    sitemap, _pages = site
    queued = []
    with patch.object(freshness, "async_task", side_effect=lambda *args, **kwargs: queued.append(args)):
        scan = scan_now(sitemap)
        FreshnessScan.objects.filter(pk=scan.pk).update(created_at=timezone.now() - timedelta(hours=1))
        manual = scan_now(sitemap, ScanTrigger.API)
    assert ("core.tasks.send_findings_email", scan.pk) in queued
    assert ("core.tasks.send_findings_email", manual.pk) not in queued

    with patch("mjml.templatetags.mjml.mjml_render", side_effect=lambda source: source):
        assert tasks.send_findings_email(scan.pk) == "Sent 2 finding(s) to 1 address(es)."
        assert tasks.send_findings_email(scan.pk) == "Nothing to send."
        assert tasks.send_findings_email(manual.pk) == "No open findings to send."
    message = mailoutbox[0]
    assert len(mailoutbox) == 1 and message.to == [profile.user.email]
    assert message.subject == "2 possibly outdated facts on acme.example"
    html = message.alternatives[0][0]
    assert "Pro plan price differs" in html and "Acme Pro is only $19 per month" in html
    assert f"https://staleaway.com/findings?sitemap={sitemap.pk}" in html
    assert "Black Friday sale has ended" in html and "Review suggested fixes" in html
