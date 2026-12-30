import base64
import io
import re
import zipfile
from datetime import date, datetime
from pathlib import Path
from xml.etree import ElementTree

import pytest
from django.core.cache import cache
from django.urls import reverse

from core.audit_workbook import COLUMNS, EXAMPLE_ROWS, HEADINGS, MAX_ROWS, build_audit_workbook
from core.sitemap_finder import Candidate, FinderInputError, Probe
from core.sitemap_inventory import sitemap_address
from core.tests.test_content_inventory import run, urlset
from core.tests.test_public_seo import schemas

pytestmark = pytest.mark.django_db

ROOT = Path(__file__).resolve().parents[2]
BLANK = ROOT / "frontend" / "vendors" / "downloads" / "content-audit-template.xlsx"
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


@pytest.fixture(autouse=True)
def clear_cache():
    from core import views

    cache.clear()
    views._sitemap_finder_global.update(window=0, count=0)
    yield
    cache.clear()


def parts(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert archive.testzip() is None
        return {name: archive.read(name) for name in archive.namelist()}


def column_a(files):
    strings = ["".join(item.itertext()) for item in ElementTree.fromstring(files["xl/sharedStrings.xml"])]
    sheet = ElementTree.fromstring(files["xl/worksheets/sheet1.xml"])
    cells = [cell for cell in sheet.iterfind(".//m:c", NS) if re.fullmatch(r"A\d+", cell.get("r"))]
    assert all(cell.get("t") == "s" and cell.find("m:f", NS) is None for cell in cells)
    return [strings[int(cell.findtext("m:v", namespaces=NS))] for cell in cells]


def test_blank_download_is_what_the_builder_makes():
    built = parts(build_audit_workbook(created=datetime(2026, 12, 30)))
    assert parts(BLANK.read_bytes()) == built, "Run scripts/build_audit_template.py"
    assert column_a(built) == ["Page address"]


def test_pages_are_text_never_formulas_and_only_plain_addresses_become_links():
    odd = ["=1+1", "https://example.com/a b", "https://example.com/100%", "https://example.com/\x01ü", "https://-/", "https://a..com/", "https://a.com:99999/"]
    files = parts(build_audit_workbook([("https://example.com/ok?a=1&b=2", date(2024, 1, 5)), *[(url, None) for url in odd]]))
    assert column_a(files) == ["Page address", "https://example.com/ok?a=1&b=2", *[url.replace("\x01", "") for url in odd]]
    links = ElementTree.fromstring(files["xl/worksheets/_rels/sheet1.xml.rels"])
    assert [link.get("Target") for link in links] == ["https://example.com/ok?a=1&b=2"]


@pytest.mark.parametrize("day,written", [(date(1, 1, 1), False), (date(1899, 12, 31), False), (date(1970, 1, 1), True)])
def test_dates_that_excel_cannot_hold_are_left_empty(day, written):
    files = parts(build_audit_workbook([("https://example.com/", day)]))
    sheet = ElementTree.fromstring(files["xl/worksheets/sheet1.xml"])
    values = [cell.findtext("m:v", namespaces=NS) for cell in sheet.iterfind(".//m:c", NS) if cell.get("r") == "B2"]
    assert values == (["25569"] if written else [])


def test_lists_rules_and_row_limit_cover_every_page():
    files = parts(build_audit_workbook([(f"https://example.com/{n}", None) for n in range(MAX_ROWS + 5)]))
    assert len(column_a(files)) == MAX_ROWS + 1
    sheet = ElementTree.fromstring(files["xl/worksheets/sheet1.xml"])
    last = MAX_ROWS + 1
    lists = {rule.get("sqref"): rule.findtext("m:formula1", namespaces=NS) for rule in sheet.iterfind(".//m:dataValidation", NS)}
    assert lists == {
        f"E2:E{last}": '"Yes,No,Not sure"',
        f"G2:G{last}": '"Keep,Update,Merge,Remove"',
        f"I2:I{last}": '"To do,In progress,Done"',
    }
    # The formulas name columns by letter, so a new column must not shift them silently.
    assert [HEADINGS[index] for index in (0, 4, 6, 7, 8, 10)] == [
        "Page address", "Facts correct?", "Decision", "Send visitors to", "Status", "Check again on"
    ]
    assert all(len(row) == len(COLUMNS) - 1 for row in EXAMPLE_ROWS)  # no visitor numbers in the example


class FakeResult:
    def __init__(self, *candidates, robots="missing", probes=("missing",), declared=(), exhausted=False):
        self.candidates = list(candidates)
        self.robots_outcome, self.declared, self.budget_exhausted = robots, list(declared), exhausted
        self.probes = [Probe(url="https://example.com/sitemap.xml", outcome=outcome) for outcome in probes]


@pytest.mark.parametrize("raw", ["example.com", "https://example.com/", "www.example.com"])
def test_a_plain_website_is_turned_into_its_sitemap(raw):
    found = FakeResult(
        Candidate("https://cdn.other.example/sitemap.xml", True),
        Candidate("https://example.com/broken.xml", True, "error"),
        Candidate("https://www.example.com/sitemap.xml", True, "index"),
        Candidate("https://example.com/news.xml", True),
    )
    assert sitemap_address(raw, finder=lambda host: found) == (
        "https://www.example.com/sitemap.xml",
        ["https://example.com/news.xml", "https://example.com/broken.xml"],
    )


def test_a_sitemap_address_skips_the_finder_and_missing_sitemaps_are_explained():
    def never(host):
        raise AssertionError("the finder must not run")

    assert sitemap_address("example.com/my.xml", finder=never) == ("https://example.com/my.xml", [])
    for raw, message in [("", "Enter a website"), ("127.0.0.1", "IP address"), ("https://[bad", "valid website")]:
        with pytest.raises(FinderInputError, match=message):
            sitemap_address(raw, finder=never)


@pytest.mark.parametrize(
    "found,message",
    [
        (FakeResult(), "No sitemap was found"),
        (FakeResult(declared=["https://example.com/sitemap.xml.gz"]), "names a sitemap that this tool cannot read"),
        (FakeResult(probes=("missing", "redirect")), "sends sitemap requests to another address"),
        (FakeResult(robots="error"), "did not answer all requests"),
        (FakeResult(probes=("error",)), "did not answer all requests"),
        (FakeResult(exhausted=True), "did not answer all requests"),
    ],
)
def test_not_found_is_claimed_only_when_the_site_answered(found, message):
    with pytest.raises(FinderInputError, match=message):
        sitemap_address("example.com", finder=lambda host: found)


def test_inventory_result_offers_the_filled_workbook(client, monkeypatch):
    responses = {("example.com", "/sitemap.xml"): (200, "", urlset(("https://example.com/b", "2025-01-01"), ("https://example.com/a", "2024-01-01")))}
    monkeypatch.setattr("core.views.sitemap_address", lambda raw: ("https://example.com/sitemap.xml", ["https://example.com/<more>.xml"]))
    monkeypatch.setattr("core.views.build_inventory", lambda raw: run(raw, responses))
    html = client.post(reverse("content_inventory"), {"sitemap": "example.com"}).content.decode()
    link = re.search(r'href="data:application/vnd\.openxmlformats[^,]*;base64,([^"]+)" download="content-audit-example\.com\.xlsx"', html)
    assert column_a(parts(base64.b64decode(link.group(1), validate=True))) == ["Page address", "https://example.com/a", "https://example.com/b"]
    assert "The site also has these sitemaps" in html and "https://example.com/&lt;more&gt;.xml" in html


def test_page_metadata_form_download_and_inbound_links(client, settings):
    settings.SITE_URL = "https://canonical.example"
    path = reverse("content_audit_template")
    assert path == "/tools/content-audit-template"
    response = client.get(path)
    html = response.content.decode()
    assert response.status_code == 200 and html.count("<h1") == 1 and "noindex" not in html
    assert f'<link rel="canonical" href="https://canonical.example{path}"' in html
    page, crumbs = schemas(response)
    assert page["@type"] == "WebPage" and page["dateModified"] == "2026-12-30" and crumbs["@type"] == "BreadcrumbList"
    assert '<form method="post" action="/tools/content-inventory#tool-result">' in html and 'name="sitemap"' in html
    assert re.search(r'href="[^"]*vendors/downloads/content-audit-template[^"]*\.xlsx" download="content-audit-template\.xlsx"', html)
    for heading in HEADINGS:
        assert f'<th scope="row">{heading}</th>' in html
    for source in ["/", "/tools", "/tools/content-inventory"]:
        assert f'href="{path}"' in client.get(source).content.decode()
