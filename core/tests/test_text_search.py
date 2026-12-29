import csv
import io
import re

import pytest
from django.core.cache import cache
from django.urls import reverse

from core.sitemap_finder import FinderInputError, FinderResult, Probe
from core.tests.test_content_inventory import urlset
from core.tests.test_public_seo import schemas
from core.text_search import (
    GIVE_UP_AFTER,
    PAGES_PER_RUN,
    find_matches,
    page_texts,
    parse_phrases,
    parse_robots_rules,
    phrase_pattern,
    robots_allows,
    search_site,
    text_search_outcome,
)
from staleaway import settings as project_settings

pytestmark = pytest.mark.django_db

PUBLIC_IP = "93.184.215.14"
PATH = "/tools/website-text-search"
FILLER = "<p>" + "Plain words about gardens and tools. " * 10 + "</p>"


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()
    yield
    cache.clear()


def page(body="", status=200, **headers):
    values = {"Location": "", "Last-Modified": "", "Content-Type": "text/html", "Content-Encoding": ""}
    values.update({name.replace("_", "-"): value for name, value in headers.items()})
    return status, values, (body + FILLER).encode()


def sitemap(*paths, host="example.com"):
    return urlset(*[(path if "://" in path else f"https://{host}{path}", "") for path in paths])


def run(pages, phrases="old price", site="https://example.com/sitemap.xml", listed=None, calls=None, robots=None, **kwargs):
    body = sitemap(*(listed or [path for path in pages if path != "/robots.txt"]))

    def page_fetcher(host, address, path, max_bytes, deadline, accept=""):
        assert address == PUBLIC_IP
        if calls is not None:
            calls.append((host, path))
        if path == "/robots.txt":
            return robots or page(status=404)
        value = pages.get(path, page(status=404))
        if isinstance(value, Exception):
            raise value
        return value

    return search_site(
        site,
        phrases,
        resolver=lambda host: PUBLIC_IP,
        fetcher=lambda host, address, path, max_bytes, deadline: (200, "", body),
        page_fetcher=page_fetcher,
        **kwargs,
    )


def hits(markup, phrase, whole_words=True):
    rows = find_matches("u", page_texts(markup), [(phrase, phrase_pattern(phrase, whole_words))])
    return [(row.place, row.count) for row in rows]


def test_parse_phrases_cleans_and_limits():
    assert parse_phrases("  Old   Name \n\nold name\n“$49”\n") == ["Old Name", '"$49"']
    for bad in ("", " \n ", "a", "x" * 101, "\n".join(f"word {n}" for n in range(11))):
        with pytest.raises(FinderInputError):
            parse_phrases(bad)


@pytest.mark.parametrize(
    "markup,phrase,expected",
    [
        ("<body><p>Now $49 a month", "$49", [("Page text", 1)]),
        ("<body><p>Now $499 a month", "$49", []),
        ("<body><p>Now $<span>49</span> a month", "$49", [("Page text", 1)]),
        ("<body><p>The <b>Acme</b>\n Classic plan", "acme classic", [("Page text", 1)]),
        ("<body><p>Acme</p><p>Classic", "Acme Classic", []),
        ("<body><a href=1>Home</a><a href=2>About</a>", "Home", [("Page text", 1)]),
        ("<body><p>Prices", "price", []),
        ("<body><p>It’s new &amp; bright", "it's new & bright", [("Page text", 1)]),
        ("<body><p>価格は旧価格です", "旧価格", [("Page text", 1)]),
        ("<body><script>old price</script><style>old price</style><!-- old price -->", "old price", []),
        ("<body><img alt='old price'><a title='old price'>x</a>", "old price", []),
        (
            "<head><title>Old price</title><meta name='description' content='Our old price'></head><body>Old price, old price",
            "old price",
            [("Page title", 1), ("Search description", 1), ("Page text", 2)],
        ),
        ("<title>Old price</title><p>Body", "old price", [("Page title", 1)]),
    ],
)
def test_matching(markup, phrase, expected):
    assert hits(markup, phrase) == expected


def test_partial_words_are_optional():
    assert hits("<body>Prices", "price", whole_words=False) == [("Page text", 1)]


def test_context_surrounds_the_first_match():
    text = "<body><p>" + "a " * 100 + "OLD price" + " b" * 100
    [match] = find_matches("u", page_texts(text), [("old price", phrase_pattern("old price", True))])
    assert match.found == "OLD price"
    assert match.before.startswith("…") and match.before.endswith("a ") and len(match.before) == 61
    assert match.after.endswith("…") and len(match.after) == 61


ROBOTS = """
User-agent: OtherBot
Disallow: /

User-agent: *
Disallow: /private/ # comment
Allow: /private/open
Disallow: /*?reply=
Disallow: /*.php$
Disallow:
"""


@pytest.mark.parametrize(
    "path,allowed",
    [
        ("/", True), ("/private/a", False), ("/private/open", True), ("/a?reply=1", False), ("/a?x=1", True),
        ("/a.php", False), ("/a.php5", True), ("/%70rivate/a", False),
    ],
)  # fmt: skip
def test_robots_rules(path, allowed):
    assert robots_allows(parse_robots_rules(ROBOTS), path) is allowed


def test_robots_group_for_this_tool_replaces_the_general_one():
    rules = parse_robots_rules("User-agent: *\nDisallow: /\n\nUser-agent: StaleawaySitemapFinder\nDisallow: /no\n")
    assert robots_allows(rules, "/yes") and not robots_allows(rules, "/no")
    assert robots_allows(parse_robots_rules(""), "/anything")


def test_robots_wildcards_stay_fast_on_hostile_input():
    assert robots_allows([(False, "/" + "*a" * 1000 + "b$")], "/" + "a" * 2000)


def test_search_reports_matches_and_what_was_not_read():
    result = run(
        {
            "/a": page("<body>The old price is here"),
            "/b": page("<body>Nothing"),
            "/gone": page(status=404),
            "/file": page("%PDF old price", Content_Type="application/pdf"),
            "/private": page("<body>old price"),
        },
        robots=page("User-agent: *\nDisallow: /private\n#"),
    )
    assert [match.url for match in result.matches] == ["https://example.com/a"]
    assert (result.total, result.read, result.refused_by_robots, result.not_html) == (5, 2, 1, 1)
    assert result.failed == [("https://example.com/gone", "HTTP 404")]
    assert result.next_start is None and not result.complete
    assert text_search_outcome(result) == "found"


def test_not_found_is_only_claimed_when_everything_was_read():
    clear = run({"/a": page("<body>Nothing"), "/b": page("<body>Nothing")})
    assert clear.complete and text_search_outcome(clear) == "not_found"
    partial = run({"/a": page("<body>Nothing"), "/b": page(status=500)})
    assert text_search_outcome(partial) == "incomplete"
    assert text_search_outcome(None) == "incomplete"


def test_page_with_almost_no_text_is_flagged():
    values = page()
    result = run({"/a": (200, values[1], b"<body><div id=root></div>")})
    assert result.little_text == 1 and not result.complete


def test_large_sites_continue_from_the_next_page():
    pages = {f"/p{number}": page(f"<body>old price {number}") for number in range(PAGES_PER_RUN + 3)}
    first = run(pages)
    assert (first.read, first.remaining, first.next_start) == (PAGES_PER_RUN, 3, PAGES_PER_RUN)
    second = run(pages, start=first.next_start)
    assert (second.read, second.next_start, second.first_position) == (3, None, PAGES_PER_RUN + 1)
    assert not {m.url for m in first.matches} & {m.url for m in second.matches}
    assert run(pages, start=9000).start == 0


def test_phrase_on_most_pages_is_marked_as_shared():
    pages = {f"/p{number}": page("<body>old price") for number in range(5)}
    pages["/p0"] = page("<body>old price and rare word")
    result = run(pages, phrases="old price\nrare word")
    assert [(row.pages, row.shared) for row in result.summaries] == [(5, True), (1, False)]


def test_search_stops_when_the_site_refuses():
    calls = []
    pages = {f"/p{number}": page(status=403) for number in range(40)}
    result = run(pages, calls=calls)
    assert result.stopped == "refused" and result.next_start is None
    assert GIVE_UP_AFTER <= len(result.failed) < 20
    limited = run({f"/p{number}": page(status=429) for number in range(40)})
    assert limited.stopped == "refused" and len(limited.failed) < 10
    assert text_search_outcome(limited) == "incomplete"


def test_time_limit_leaves_the_rest_for_the_next_search():
    now = {"value": 0.0}

    def clock():
        now["value"] += 0.5
        return now["value"]

    result = run({f"/p{number}": page("<body>x") for number in range(PAGES_PER_RUN)}, clock=clock)
    assert result.stopped == "time" and 0 < result.read < PAGES_PER_RUN
    assert result.next_start == result.attempted


def test_unreadable_robots_file_means_no_page_is_opened():
    calls = []
    result = run({"/a": page("<body>old price")}, robots=page(status=503), calls=calls)
    assert result.read == 0 and calls == [("example.com", "/robots.txt")]


def test_only_the_entered_site_is_opened():
    calls = []
    result = run(
        {"/a": page(status=302, Location="https://elsewhere.net/x"), "/b": page(status=301, Location="/a2"), "/a2": page("<body>old price")},
        listed=["/a", "/b", "https://elsewhere.net/old", "https://127.0.0.1/x"],
        calls=calls,
    )
    assert {host for host, _ in calls} == {"example.com"}
    assert result.other_host == 2
    assert result.failed == [("https://example.com/a", "redirects elsewhere")]
    assert [match.url for match in result.matches] == ["https://example.com/b"]


def test_redirect_into_a_disallowed_path_is_not_followed():
    calls = []
    run(
        {"/a": page(status=301, Location="/private/a"), "/private/a": page("<body>old price")},
        listed=["/a"], robots=page("User-agent: *\nDisallow: /private\n#"), calls=calls,
    )  # fmt: skip
    assert ("example.com", "/private/a") not in calls


def finder(*urls, outcome="urlset"):
    return lambda host: FinderResult(
        host=host, robots_outcome="found", declared=list(urls), probes=[Probe(url, outcome) for url in urls]
    )


def test_domain_input_uses_the_sites_own_sitemap():
    pages = {"/a": page("<body>old price")}
    result = run(pages, site="example.com", finder=finder("https://other.net/sitemap.xml", "https://www.example.com/map.xml"))
    assert result.sitemap_url == "https://www.example.com/map.xml"
    with pytest.raises(FinderInputError, match="No sitemap was found"):
        run(pages, site="example.com", finder=finder("https://other.net/sitemap.xml"))


def test_host_limit_is_checked_before_any_request():
    asked, calls = [], []

    def refuse(host):
        asked.append(host)
        return False

    with pytest.raises(FinderInputError, match="searched several times"):
        run({"/a": page()}, site="https://www.example.com/sitemap.xml", allow_host=refuse, calls=calls)
    assert asked == ["example.com"] and calls == []


def test_csv_is_safe_for_spreadsheets():
    result = run({"/a": page('<body>=1+1 old price, "quoted"')}, phrases="=1+1")
    rows = list(csv.reader(io.StringIO(result.to_csv())))
    assert rows[0] == ["url", "phrase", "times", "where", "context", "action", "notes"]
    assert rows[1][1] == "'=1+1" and rows[1][4].startswith("'=1+1 old price")


# --- the page -----------------------------------------------------------------------------


def use_result(monkeypatch, pages, **kwargs):
    def fake(site, phrases, **options):
        options.pop("allow_host")
        return run(pages, phrases=phrases, **kwargs, **options)

    monkeypatch.setattr("core.views.search_site", fake)


def test_page_is_public_indexable_and_linked(client):
    assert reverse("website_text_search") == PATH
    response = client.get(PATH)
    html = response.content.decode()
    assert response.status_code == 200
    assert f'<link rel="canonical" href="http://testserver{PATH}" />' in html or f"{PATH}" in html
    data = schemas(html)
    assert data["WebApplication"]["offers"]["price"] == "0"
    assert 'id="tool-result"' not in html and 'id="public-tool-outcome"' not in html
    for source in ["/", "/tools", "/tools/content-inventory"]:
        assert f'href="{PATH}"' in client.get(source).content.decode(), source


def test_result_page_escapes_everything_and_keeps_input_out_of_urls(client, monkeypatch, settings):
    settings.POSTHOG_API_KEY = "synthetic-public-project-key"
    use_result(monkeypatch, {"/a": page("<body>&lt;script&gt;alert(1)&lt;/script&gt; old price")})
    response = client.post(PATH, {"site": "example.com", "phrases": "<script>alert(1)</script>\nold price"})
    html = response.content.decode()
    assert "<script>alert(1)" not in html
    assert "Found on 1 page of example.com" in html
    assert html.count('id="tool-result"') == 1
    assert re.search(r'<script id="public-tool-outcome" type="application/json">"found"</script>', html)
    config = re.search(r'<script id="public-analytics-config" type="application/json">(.*?)</script>', html)[1]
    assert "example.com" not in config and "old price" not in config


def test_next_pages_button_carries_the_search(client, monkeypatch):
    pages = {f"/p{number}": page("<body>old price") for number in range(PAGES_PER_RUN + 1)}
    use_result(monkeypatch, pages)
    html = client.post(PATH, {"site": "example.com", "phrases": "old price", "partial": "1"}).content.decode()
    assert "1 page not searched yet" in html
    assert f'name="start" value="{PAGES_PER_RUN}"' in html and 'type="hidden" name="partial" value="1"' in html
    html = client.post(PATH, {"site": "x", "phrases": "old price", "start": str(PAGES_PER_RUN)}).content.decode()
    assert f"covered numbers {PAGES_PER_RUN + 1} to {PAGES_PER_RUN + 1}" in html and 'name="start"' not in html
    assert client.post(PATH, {"site": "x", "phrases": "old price", "start": "²"}).status_code == 200


def test_errors_and_limits(client, settings, monkeypatch):
    failed = client.post(PATH, {"site": "127.0.0.1", "phrases": "old price"}).content.decode()
    assert failed.count('id="tool-result"') == 1 and "rather than an IP address" in failed
    use_result(monkeypatch, {"/a": page("<body>old price")})
    codes = [client.post(PATH, {"site": "x", "phrases": "old price"}).status_code for _ in range(5)]
    assert codes == [200, 200, 200, 200, 429]
    settings.SITEMAP_FINDER_ENABLED = False
    assert client.post(PATH, {"site": "x", "phrases": "old price"}).status_code == 503


def test_errors_never_reach_error_reporting():
    event = {"transaction": PATH, "request": {"data": {"site": "x", "phrases": "y"}}}
    assert "data" not in project_settings.sentry_before_send(event, {}).get("request", {})
    assert project_settings.sentry_before_send_transaction({"transaction": PATH}, {}) is None
