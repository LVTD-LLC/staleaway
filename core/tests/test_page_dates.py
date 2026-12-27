import gzip
import re
import time
from datetime import date, datetime, timedelta, timezone
from xml.etree import ElementTree

import pytest
from django.core.cache import cache
from django.urls import reverse

from core.models import Page, Sitemap
from core.page_dates import (
    PAGE_MAX_BYTES,
    check_page_dates,
    normalize_page_url,
    page_dates_outcome,
    page_signals,
    parse_date,
)
from core.sitemap_finder import FinderInputError
from core.tests.test_content_inventory import index, urlset
from core.tests.test_public_seo import schemas
from staleaway import settings as project_settings

pytestmark = pytest.mark.django_db

PUBLIC_IP = "93.184.215.14"
NOW = datetime(2026, 12, 23, 8, 0, tzinfo=timezone.utc)
PATH = "/tools/last-updated-checker"


@pytest.fixture(autouse=True)
def clear_cache():
    from core import views

    cache.clear()
    views._sitemap_finder_global.update(window=0, count=0)
    yield
    cache.clear()


def page(body="", status=200, **headers):
    values = {"Location": "", "Last-Modified": "", "Content-Type": "text/html", "Content-Encoding": ""}
    values.update({name.replace("_", "-"): value for name, value in headers.items()})
    return status, values, body.encode() if isinstance(body, str) else body


def run(raw, pages, files=None, hosts=None, calls=None):
    files = files or {}

    def page_fetcher(host, address, path, max_bytes, deadline, accept):
        if calls is not None:
            calls.append((host, path))
        value = pages.get((host, path), page(status=404))
        if isinstance(value, Exception):
            raise value
        return value

    def fetcher(host, address, path, max_bytes, deadline):
        if calls is not None:
            calls.append((host, path))
        return files.get((host, path), (404, "", b""))

    def resolver(host):
        if hosts is not None and host not in hosts:
            raise FinderInputError("That domain does not point to a public internet address.")
        return PUBLIC_IP

    return check_page_dates(raw, resolver=resolver, page_fetcher=page_fetcher, fetcher=fetcher, now=NOW)


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("example.com", ("example.com", "/")),
        ("http://Example.com/About?a=1#team", ("example.com", "/About?a=1")),
        ("https://example.com/über", ("example.com", "/%C3%BCber")),
        ("https://example.com/a%20b", ("example.com", "/a%20b")),
    ],
)
def test_normalize_page_url(raw, expected):
    assert normalize_page_url(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "", "https://example.com/a b", "https://127.0.0.1/", "localhost", "https://user:pw@example.com/",
        "https://example.com:8443/", "ftp://example.com/", "https://example.com/" + "a" * 2200,
    ],
)
def test_normalize_page_url_rejects_unsafe_input(raw):
    with pytest.raises(FinderInputError):
        normalize_page_url(raw)


@pytest.mark.parametrize(
    "value,expected",
    [
        ("2026-03-04T10:00:00Z", date(2026, 3, 4)),
        ("20260304", date(2026, 3, 4)),
        ("March 4, 2026", date(2026, 3, 4)),
        ("4th Sept. 2026", date(2026, 9, 4)),
        ("Wed, 04 Mar 2026 10:00:00 GMT", date(2026, 3, 4)),
        ("03/04/2026", None),
        ("2026-13-40", None),
        ("soon", None),
        ("", None),
    ],
)
def test_parse_date_never_guesses(value, expected):
    assert parse_date(value) == expected


def test_page_signals_order_and_scope():
    text = """
    <!-- <meta property="article:modified_time" content="2001-01-01"> -->
    <meta content='2026-02-02T00:00:00Z' property='article:modified_time'>
    <meta property="article:published_time" content="2025-01-01">
    <script type="application/ld+json">{"@graph":[
      {"@type":"Article","dateModified":"2026-03-03","datePublished":"2025-01-01",
       "comment":[{"@type":"Comment","dateModified":"2026-12-01"}]},
      {"@type":"Review","dateModified":"2026-11-01"}]}</script>
    <script>var note = "Last updated: May 5, 2026";</script>
    <p>Last <b>updated</b>: 4 April 2026</p>
    """
    rows = [(item.kind, item.source, item.day) for item in page_signals(text)]
    assert rows == [
        ("updated", "Structured data dateModified (Article)", date(2026, 3, 3)),
        ("updated", "Meta tag article:modified_time", date(2026, 2, 2)),
        ("updated", "Visible text on the page", date(2026, 4, 4)),
        ("published", "Structured data datePublished (Article)", date(2025, 1, 1)),
        ("published", "Meta tag article:published_time", date(2025, 1, 1)),
    ]


def test_listing_pages_with_several_dates_are_not_attributed_to_the_page():
    text = "<p>Updated March 1, 2026</p><p>Updated March 9, 2026</p>"
    text += '<time itemprop="dateModified" datetime="2026-01-01"></time><time itemprop="dateModified" datetime="2026-01-02">'
    assert page_signals(text) == []


@pytest.mark.parametrize(
    "text",
    [
        "<script " * 130_000,
        "<!--" * 250_000,
        '<script type="application/ld+json">' * 28_000,
        "<meta a=" + 'a="' * 330_000,
        '<meta a="b=\'c= ' * 65_000,
        '<script type="application/ld+json">' + "[" * 190_000 + "</script>",
        "updated on 1 " * 80_000,
        "<style>" * 140_000,
    ],
)
def test_hostile_markup_stays_fast(text):
    started = time.monotonic()
    page_signals(text)
    assert time.monotonic() - started < 3


@pytest.mark.parametrize(
    "text",
    [
        "<p>The law changed on 6 April 2024.</p>",
        "<p>Our privacy policy was updated on May 1, 2023.</p>",
        "<p>Rates were last updated on May 1, 2023 by the bank.</p>",
        "<p>The wage rules – updated 6 April 2024 – apply to all staff.</p>",
        "<p>See our privacy policy, last updated May 1, 2023.</p>",
    ],
)
def test_dates_inside_sentences_are_not_page_dates(text):
    assert page_signals(text) == []


@pytest.mark.parametrize(
    "text",
    [
        "<p>This page was last modified on <time>Oct 21, 2026</time> by contributors</p>",
        "<p>By Ann · Published May 1, 2026 · Updated October 21, 2026</p>",
        "<li> This page was last edited on 21 October 2026, at 00:32</li>",
        "<dl><dt>Last updated</dt> <dd>21 October 2026</dd></dl>",
        "<tr><th>Last modified</th><td>2026-10-21</td></tr>",
        "<p>Last updated:<br>21 October 2026</p>",
        "<p>Opening hours (Updated 21 October 2026)</p>",
        "<p>By Jane Doe. Last updated: 21 October 2026</p>",
        "<p>Published 1 Jan 2024, last updated 21 October 2026</p>",
    ],
)
def test_visible_update_lines_are_read(text):
    assert [item.day for item in page_signals(text)] == [date(2026, 10, 21)]


def test_structured_data_lists_count_only_when_they_name_the_page():
    cards = "".join(
        f'<script type="application/ld+json">{{"@type":"BlogPosting","url":"https://example.com/{day}",'
        f'"dateModified":"2026-01-0{day}"}}</script>'
        for day in range(1, 5)
    )
    assert page_signals(cards, "https://example.com/") == []
    assert [item.day for item in page_signals(cards, "https://www.example.com/3/?utm_source=x")] == [date(2026, 1, 3)]
    unnamed = '<script type="application/ld+json">[{"@type":"Article","dateModified":"2026-01-02"},{"@type":"Article","dateModified":"0001-01-01"}]</script>'
    assert date(2026, 1, 2) in [item.day for item in page_signals(unnamed, "https://example.com/")]


def test_odd_encodings_and_entities_do_not_break_or_stall():
    body = '<meta name="last-modified" content="2026-01-01">'
    for charset in ("punycode", "idna", "undefined", "unicode_escape", "nonsense"):
        started = time.monotonic()
        result = run("example.com", {("example.com", "/"): page(body + "ba" * 400_000, Content_Type=f"text/html; charset={charset}")})
        assert result.best.day == date(2026, 1, 1) and time.monotonic() - started < 3
    long_entity = run("example.com", {("example.com", "/"): page(body + "<p>&#" + "9" * 5000 + ";</p>")})
    assert long_entity.best.day == date(2026, 1, 1)
    brotli = run("example.com", {("example.com", "/"): page(body, Content_Encoding="br")})
    assert brotli.page_outcome == "error" and page_dates_outcome(brotli) == "incomplete"
    packed = run("example.com", {("example.com", "/"): page(gzip.compress(body.encode()), Content_Encoding="gzip")})
    assert packed.best.day == date(2026, 1, 1) and not packed.page_truncated
    bomb = run("example.com", {("example.com", "/"): page(gzip.compress(b" " * 5_000_000), Content_Encoding="gzip")})
    assert bomb.page_truncated


def test_placeholder_dates_are_doubtful():
    result = run("example.com", {("example.com", "/"): page(Last_Modified="Thu, 01 Jan 1970 00:00:00 GMT")})
    assert result.best is None and "placeholder" in result.signals[0].caution


def test_comment_opener_inside_json_ld_keeps_the_date():
    text = '<script type="application/ld+json">{"@type":"Article","articleBody":"<!-- x","dateModified":"2026-01-01"}</script>'
    assert [item.day for item in page_signals(text)] == [date(2026, 1, 1)]


def test_sitemap_date_shared_by_most_pages_is_doubtful():
    rows = [(f"https://example.com/p{number}", "2026-12-20") for number in range(19)]
    files = {("example.com", "/sitemap.xml"): (200, "", urlset(*rows, ("https://example.com/other", "2026-01-01")))}
    result = run("example.com/p1", {("example.com", "/p1"): page()}, files)
    assert result.sitemap_outcome == "listed" and result.best is None
    assert "19 of 20 dated pages" in result.signals[0].caution
    assert page_dates_outcome(result) == "not_found"
    other = run("example.com/other/", {("example.com", "/other/"): page()}, files)
    assert other.best.source == "Sitemap lastmod" and other.best.day == date(2026, 1, 1)


def test_declared_index_stops_at_the_child_that_lists_the_page():
    files = {
        ("example.com", "/robots.txt"): (200, "", b"Sitemap: https://example.com/map.xml"),
        ("example.com", "/map.xml"): (200, "", index("https://example.com/a.xml", "https://example.com/b.xml", "https://example.com/c.xml")),
        ("example.com", "/a.xml"): (200, "", urlset(("https://example.com/x", "2026-05-05"))),
        ("example.com", "/b.xml"): (200, "", urlset(("https://www.example.com/page", "2026-06-06"))),
    }
    calls = []
    result = run("example.com/page", {("example.com", "/page"): page()}, files, calls=calls)
    assert result.best.day == date(2026, 6, 6)
    assert ("example.com", "/b.xml") in calls and ("example.com", "/c.xml") not in calls


def test_header_written_at_request_time_and_future_dates_are_not_used():
    fresh = (NOW - timedelta(minutes=3)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    result = run("example.com", {("example.com", "/"): page(Last_Modified=fresh)})
    assert result.best is None and "reflects the request" in result.signals[0].caution
    old = run("example.com", {("example.com", "/"): page(Last_Modified="Thu, 15 Dec 2022 10:54:02 GMT")})
    assert old.best.day == date(2022, 12, 15) and old.header_only and old.days_ago == 1469
    future = run("example.com", {("example.com", "/"): page('<meta name="last-modified" content="2027-06-01">')})
    assert future.best is None and "future" in future.signals[0].caution


def test_disagreeing_dates_are_flagged():
    body = '<meta property="article:modified_time" content="2026-01-01"><p>Updated on December 1, 2026</p>'
    result = run("example.com", {("example.com", "/"): page(body)})
    assert result.best.day == date(2026, 1, 1)
    assert [item.source for item in result.disagreeing] == ["Visible text on the page"]


def test_redirects_stay_on_the_same_site_and_are_resolved_again():
    body = '<meta property="article:modified_time" content="2026-01-01">'
    pages = {
        ("example.com", "/a"): page(status=301, Location="https://www.example.com/b"),
        ("www.example.com", "/b"): page(body),
        ("example.com", "/away"): page(status=302, Location="https://other.example/"),
        ("example.com", "/loop"): page(status=302, Location="/loop"),
        ("example.com", "/port"): page(status=302, Location="https://example.com:8443/"),
        ("example.com", "/inner"): page(status=302, Location="https://www.example.com/private"),
    }
    result = run("example.com/a", pages)
    assert result.url == "https://www.example.com/b" and result.redirected_from == "https://example.com/a"
    assert result.best.day == date(2026, 1, 1)
    for path in ("/away", "/loop", "/port"):
        calls = []
        stopped = run("example.com" + path, pages, calls=calls)
        assert stopped.page_outcome == "redirect" and calls == [("example.com", path)]
        assert page_dates_outcome(stopped) == "incomplete"
    with pytest.raises(FinderInputError):
        run("example.com/inner", pages, hosts={"example.com"})


def test_missing_blocked_and_partial_pages():
    assert run("example.com/x", {}).page_outcome == "missing"
    files = {("example.com", "/sitemap.xml"): (200, "", urlset(("https://example.com/x", "2026-02-02")))}
    blocked = run("example.com/x", {("example.com", "/x"): page(status=403)}, files)
    assert blocked.page_detail == "HTTP 403" and blocked.best.day == date(2026, 2, 2)
    failed = run("example.com/x", {("example.com", "/x"): TimeoutError()})
    assert failed.page_outcome == "error" and page_dates_outcome(failed) == "incomplete"
    large = run("example.com/x", {("example.com", "/x"): page(b" " * PAGE_MAX_BYTES)})
    assert large.page_truncated and page_dates_outcome(large) == "incomplete"
    pdf = run("example.com/x", {("example.com", "/x"): page("Updated March 1, 2026", Content_Type="application/pdf")})
    assert pdf.page_outcome == "not_html" and pdf.signals == []
    assert page_dates_outcome(None) == "incomplete"


def test_page_metadata_schema_sitemap_and_links(client, settings):
    settings.SITE_URL = "https://canonical.example"
    assert reverse("last_updated_checker") == PATH
    response = client.get(PATH)
    assert response.status_code == 200
    html = response.content.decode()
    assert f'<link rel="canonical" href="https://canonical.example{PATH}"' in html
    assert "noindex" not in html and html.count("<h1") == 1
    assert "Website Last Updated Checker" in re.search(r"<title>(.*?)</title>", html).group(1)
    data = schemas(response)
    assert data[0]["@type"] == "WebApplication" and data[0]["dateModified"] == "2026-12-23"
    for source in ["/tools", "/tools/sitemap-finder", "/tools/content-inventory"]:
        assert f'href="{PATH}"' in client.get(source).content.decode()
    root = ElementTree.fromstring(client.get("/sitemap.xml").content)
    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    entries = {r.findtext("sm:loc", namespaces=ns): r.findtext("sm:lastmod", namespaces=ns) for r in root.findall("sm:url", ns)}
    assert [value for url, value in entries.items() if url.endswith(PATH)] == ["2026-12-23"]


def test_post_escapes_site_values_and_keeps_the_address_private(client, settings, monkeypatch):
    settings.POSTHOG_API_KEY = "synthetic-project-key"
    settings.SITE_URL = "http://testserver"
    body = """<meta property="article:modified_time" content="2026-01-01&lt;img src=x&gt;">"""
    body += '<script type="application/ld+json">{"dateModified":"2026-01-01\\ud800"}</script>'
    pages = {("example.com", "/secret-path"): page(body)}
    monkeypatch.setattr("core.views.check_page_dates", lambda raw: run(raw, pages))
    before = (Page.objects.count(), Sitemap.objects.count())
    response = client.post(PATH, {"page": "https://example.com/secret-path"})
    html = response.content.decode()
    assert response.status_code == 200 and "Last updated January 1, 2026, according to the site" in html
    assert html.count('id="tool-result"') == 1 and '<h3 id="tool-result" tabindex="-1">Last updated' in html
    assert "<img src=x>" not in html and "&lt;img src=x&gt;" in html
    assert 'href="https://web.archive.org/web/*/https://example.com/secret-path"' in html
    assert (Page.objects.count(), Sitemap.objects.count()) == before
    config = re.search(r'<script id="public-analytics-config" type="application/json">(.*?)</script>', html).group(1)
    assert "example.com" not in config and "secret-path" not in config
    outcome = re.search(r'<script id="public-tool-outcome" type="application/json">(.*?)</script>', html).group(1)
    assert outcome == '"found"'


def test_post_input_error_kill_switch_and_rate_limit(client, settings, monkeypatch):
    assert "rather than an IP address" in client.post(PATH, {"page": "https://127.0.0.1/"}).content.decode()
    monkeypatch.setattr("core.views._sitemap_finder_allowed", lambda request: False)
    assert client.post(PATH, {"page": "example.com"}).status_code == 429
    settings.SITEMAP_FINDER_ENABLED = False
    assert client.post(PATH, {"page": "example.com"}).status_code == 503


def test_sentry_scrubs_checker_requests():
    event = {"transaction": PATH, "request": {"data": {"page": "x"}}}
    assert "data" not in project_settings.sentry_before_send(event, {})["request"]
    assert project_settings.sentry_before_send_transaction({"transaction": PATH}, {}) is None


def test_guides_are_linked_only_when_published(client):
    from core.choices import BlogPostStatus
    from core.models import BlogPost

    slugs = ("sitemap-lastmod", "find-outdated-website-content", "website-content-review-checklist")
    for slug in slugs:
        BlogPost.objects.create(slug=slug, title=slug, content="Body", tags="", status=BlogPostStatus.DRAFT)
    html = client.get(PATH).content.decode()
    assert not any(f"/blog/{slug}" in html for slug in slugs)
    BlogPost.objects.update(status=BlogPostStatus.PUBLISHED)
    html = client.get(PATH).content.decode()
    assert all(f'href="/blog/{slug}"' in html for slug in slugs)
