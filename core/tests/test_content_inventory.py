import csv
import io
import re
from datetime import date
from xml.etree import ElementTree

import pytest
from django.core.cache import cache
from django.urls import reverse

from core import sitemap_inventory
from core.models import Page, Sitemap
from core.sitemap_finder import FinderInputError
from core.sitemap_inventory import build_inventory, inventory_outcome, normalize_sitemap_url, parse_sitemap
from core.tests.test_public_seo import schemas
from staleaway import settings as project_settings

pytestmark = pytest.mark.django_db

PUBLIC_IP = "93.184.215.14"
TODAY = date(2026, 12, 13)
NS = 'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"'


@pytest.fixture(autouse=True)
def clear_cache():
    from core import views

    cache.clear()
    views._sitemap_finder_global.update(window=0, count=0)
    yield
    cache.clear()


def urlset(*rows):
    body = "".join(
        f"<url><loc>{loc}</loc>{f'<lastmod>{lastmod}</lastmod>' if lastmod else ''}</url>" for loc, lastmod in rows
    )
    return f'<?xml version="1.0" encoding="UTF-8"?><urlset {NS}>{body}</urlset>'.encode()


def index(*locs):
    body = "".join(f"<sitemap><loc>{loc}</loc></sitemap>" for loc in locs)
    return f"<sitemapindex {NS}>{body}</sitemapindex>".encode()


def fake_fetcher(responses, calls=None):
    def fetcher(host, address, path, max_bytes, deadline):
        if calls is not None:
            calls.append((host, address, path, max_bytes))
        value = responses.get((host, path), (404, "", b""))
        if isinstance(value, Exception):
            raise value
        return value

    return fetcher


def run(raw, responses, calls=None, clock=None):
    kwargs = {"resolver": lambda host: PUBLIC_IP, "fetcher": fake_fetcher(responses, calls), "today": TODAY}
    if clock:
        kwargs["clock"] = clock
    return build_inventory(raw, **kwargs)


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("https://Example.com/sitemap.xml", "https://example.com/sitemap.xml"),
        ("example.com/post-sitemap.xml", "https://example.com/post-sitemap.xml"),
        ("http://example.com/sitemap.xml?page=2", "https://example.com/sitemap.xml?page=2"),
    ],
)
def test_normalize_sitemap_url(raw, expected):
    assert normalize_sitemap_url(raw)[0] == expected


@pytest.mark.parametrize(
    "raw,message",
    [
        ("example.com", "full sitemap address"),
        ("https://example.com/", "full sitemap address"),
        ("https://example.com/sitemap.xml.gz", ".gz"),
        ("https://127.0.0.1/sitemap.xml", "IP address"),
        ("https://example.com:8443/sitemap.xml", "port"),
        ("", "Enter a sitemap address"),
        ("https://" + "a" * 400 + ".example/sitemap.xml", "without spaces"),
        ("https://example.com/" + "s" * 2100 + ".xml", "too long"),
    ],
)
def test_normalize_sitemap_url_rejects(raw, message):
    with pytest.raises(FinderInputError, match=message):
        normalize_sitemap_url(raw)


def test_parse_sitemap_rejects_entities_and_non_sitemaps():
    bomb = b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">]><urlset><url><loc>&lol;</loc></url></urlset>'
    with pytest.raises(ValueError):
        parse_sitemap(bomb)
    with pytest.raises(ValueError):
        parse_sitemap(b"<html><body>hi</body></html>")
    with pytest.raises(ElementTree.ParseError):
        parse_sitemap(b"<urlset><url>")


def test_urlset_lists_pages_oldest_first_with_age_counts_and_safe_csv():
    body = urlset(
        ("https://example.com/new", "2026-12-01"),
        ("https://example.com/old", "2024-01-05T10:00:00+00:00"),
        ("https://example.com/middle", "2026-03-01"),
        ("https://example.com/undated", ""),
        ("https://example.com/old", "2024-01-05"),
        ("javascript:alert(1)", ""),
        ("https://example.com/bad-date", "yesterday"),
        ("=HYPERLINK(1)", ""),
    )
    result = run("https://example.com/sitemap.xml", {("example.com", "/sitemap.xml"): (200, "", body)})
    assert [e.url for e in result.sorted_entries()] == [
        "https://example.com/old",
        "https://example.com/middle",
        "https://example.com/new",
        "https://example.com/undated",
        "https://example.com/bad-date",
    ]
    assert result.age_counts() == {"recent": 1, "middle": 1, "old": 1, "undated": 2}
    assert result.complete and inventory_outcome(result) == "found"
    rows = list(csv.reader(io.StringIO(result.to_csv())))
    assert rows[0] == ["url", "sitemap_lastmod", "days_since_lastmod", "owner", "review_action", "notes"]
    assert rows[1][0] == "https://example.com/old" and rows[1][2] == str((TODAY - date(2024, 1, 5)).days)
    assert all(not row[0].startswith(("=", "+", "-", "@")) for row in rows)


def test_future_dates_and_long_urls_are_not_trusted():
    body = urlset(("https://example.com/future", "2030-01-01"), ("https://example.com/" + "x" * 1200, ""))
    result = run("https://example.com/s.xml", {("example.com", "/s.xml"): (200, "", body)})
    assert [e.url for e in result.entries] == ["https://example.com/future"]
    assert result.entries[0].lastmod_date is None and result.skipped_entries == 1
    assert result.age_counts()["undated"] == 1


def test_large_index_is_streamed_and_marked_incomplete(monkeypatch):
    monkeypatch.setattr(sitemap_inventory, "MAX_INDEX_CHILDREN_READ", 5)
    monkeypatch.setattr(sitemap_inventory, "MAX_ENTRIES", 1)
    children = [f"https://example.com/c{n}.xml" for n in range(50)]
    responses = {("example.com", "/i.xml"): (200, "", index(*children))}
    result = run("https://example.com/i.xml", responses)
    assert result.index_truncated and not result.complete
    assert result.children_not_opened == 0 and len(result.files) == 1 + 7


def test_csv_cells_that_look_like_formulas_are_neutralized():
    result = sitemap_inventory.InventoryResult(sitemap_url="x", host="example.com", today=TODAY)
    result.entries.append(sitemap_inventory.InventoryEntry(url="https://example.com/a", lastmod="=1+1"))
    rows = list(csv.reader(io.StringIO(result.to_csv())))
    assert rows[1][1] == "'=1+1"


def test_index_reads_same_host_children_only_and_reports_the_rest():
    children = [f"https://example.com/child-{n}.xml" for n in range(12)]
    responses = {
        ("example.com", "/sitemap_index.xml"): (
            200,
            "",
            index(*children, "https://cdn.other.example/s.xml", "http://example.com/insecure.xml"),
        ),
        ("example.com", "/child-0.xml"): (200, "", urlset(("https://example.com/a", "2026-01-01"))),
        ("example.com", "/child-1.xml"): (200, "", index("https://example.com/deeper.xml")),
        ("example.com", "/child-2.xml"): (301, "https://example.com/moved.xml", b""),
    }
    calls = []
    result = run("https://example.com/sitemap_index.xml", responses, calls)
    assert [c[2] for c in calls] == ["/sitemap_index.xml"] + [f"/child-{n}.xml" for n in range(10)]
    assert all(c[0] == "example.com" and c[1] == PUBLIC_IP for c in calls)
    assert [e.url for e in result.entries] == ["https://example.com/a"]
    assert result.children_not_opened == 2 and result.other_host_children == 2
    outcomes = [f.outcome for f in result.files]
    assert outcomes[:4] == ["index", "urlset", "nested_index", "redirect"] and outcomes[4] == "missing"
    assert not result.complete and inventory_outcome(result) == "partial"


def test_entry_cap_and_size_cap(monkeypatch):
    monkeypatch.setattr(sitemap_inventory, "MAX_ENTRIES", 3)
    body = urlset(*[(f"https://example.com/p{n}", "") for n in range(5)])
    result = run("https://example.com/s.xml", {("example.com", "/s.xml"): (200, "", body)})
    assert len(result.entries) == 3 and result.entries_truncated and inventory_outcome(result) == "partial"
    monkeypatch.setattr(sitemap_inventory, "MAX_FILE_BYTES", 10)
    big = run("https://example.com/s.xml", {("example.com", "/s.xml"): (200, "", b"x" * 10)})
    assert big.files[0].outcome == "too_large" and inventory_outcome(big) == "incomplete"


def test_missing_and_failures_are_not_treated_as_empty():
    missing = run("https://example.com/s.xml", {})
    assert missing.files[0].outcome == "missing" and inventory_outcome(missing) == "not_found"
    failed = run("https://example.com/s.xml", {("example.com", "/s.xml"): TimeoutError()})
    assert failed.files[0].outcome == "error" and inventory_outcome(failed) == "incomplete"
    assert inventory_outcome(None) == "incomplete"


def test_page_metadata_schema_sitemap_and_links(client, settings):
    settings.SITE_URL = "https://canonical.example"
    path = reverse("content_inventory")
    assert path == "/tools/content-inventory"
    response = client.get(path)
    assert response.status_code == 200
    html = response.content.decode()
    assert f'<link rel="canonical" href="https://canonical.example{path}"' in html
    title = re.search(r"<title>(.*?)</title>", html).group(1)
    assert "Content Inventory Tool" in title and "noindex" not in html and html.count("<h1") == 1
    data = schemas(response)
    assert data[0]["@type"] == "WebApplication" and data[0]["dateModified"] == "2026-12-30"
    for source in ["/tools", "/tools/sitemap-finder"]:
        assert f'href="{path}"' in client.get(source).content.decode()
    root = ElementTree.fromstring(client.get("/sitemap.xml").content)
    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    entries = {r.findtext("sm:loc", namespaces=ns): r.findtext("sm:lastmod", namespaces=ns) for r in root.findall("sm:url", ns)}
    assert [v for u, v in entries.items() if u.endswith(path)] == ["2026-12-30"]


def test_post_renders_inventory_without_persisting_or_leaking_to_analytics(client, settings, monkeypatch):
    settings.POSTHOG_API_KEY = "synthetic-project-key"
    settings.SITE_URL = "http://testserver"
    responses = {("example.com", "/sitemap.xml"): (200, "", urlset(("https://example.com/private-ish", "2025-01-01")))}
    monkeypatch.setattr("core.views.build_inventory", lambda raw: run(raw, responses))
    before = (Page.objects.count(), Sitemap.objects.count())
    response = client.post(reverse("content_inventory"), {"sitemap": "https://example.com/sitemap.xml"})
    assert response.status_code == 200
    html = response.content.decode()
    assert html.count('id="tool-result"') == 1 and '<h3 id="tool-result" tabindex="-1">Inventory for' in html
    assert "Inventory for example.com" in html and "https://example.com/private-ish" in html
    assert 'download="content-inventory-example.com.csv"' in html and "data:text/csv" in html
    assert (Page.objects.count(), Sitemap.objects.count()) == before
    config = re.search(r'<script id="public-analytics-config" type="application/json">(.*?)</script>', html).group(1)
    assert "example.com" not in config
    outcome = re.search(r'<script id="public-tool-outcome" type="application/json">(.*?)</script>', html).group(1)
    assert outcome == '"found"'


def test_post_input_error_and_shared_kill_switch(client, settings, monkeypatch):
    response = client.post(reverse("content_inventory"), {"sitemap": "example.com/sitemap.xml.gz"})
    assert "Compressed .gz sitemaps" in response.content.decode()
    settings.SITEMAP_FINDER_ENABLED = False
    calls = []
    monkeypatch.setattr("core.views.build_inventory", lambda raw: calls.append(raw))
    paused = client.post(reverse("content_inventory"), {"sitemap": "https://example.com/sitemap.xml"})
    assert paused.status_code == 503 and calls == []


def test_sentry_scrubs_inventory_requests():
    event = {"transaction": "/tools/content-inventory", "request": {"data": {"sitemap": "x"}}}
    assert "data" not in project_settings.sentry_before_send(event, {})["request"]
    assert project_settings.sentry_before_send_transaction({"transaction": "/tools/content-inventory"}, {}) is None


def test_outdated_content_guide_link_only_when_published(client):
    from core.choices import BlogPostStatus
    from core.models import BlogPost

    assert "/blog/find-outdated-website-content" not in client.get(reverse("content_inventory")).content.decode()
    post = BlogPost.objects.create(
        slug="find-outdated-website-content",
        title="How to find outdated content on your website",
        content="Body",
        tags="",
        status=BlogPostStatus.DRAFT,
    )
    assert post.get_absolute_url() not in client.get(reverse("content_inventory")).content.decode()
    post.status = BlogPostStatus.PUBLISHED
    post.save()
    assert f'href="{post.get_absolute_url()}"' in client.get(reverse("content_inventory")).content.decode()


def test_lastmod_guide_link_only_when_published(client):
    from core.choices import BlogPostStatus
    from core.models import BlogPost

    path = reverse("content_inventory")
    post = BlogPost.objects.create(
        slug="sitemap-lastmod",
        title="Sitemap lastmod: can you trust the date?",
        content="Body",
        tags="",
        status=BlogPostStatus.DRAFT,
    )
    assert post.get_absolute_url() not in client.get(path).content.decode()
    post.status = BlogPostStatus.PUBLISHED
    post.save()
    assert f'href="{post.get_absolute_url()}"' in client.get(path).content.decode()
