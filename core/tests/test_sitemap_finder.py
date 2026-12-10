import re
import socket
from xml.etree import ElementTree

import pytest
from django.core.cache import cache
from django.urls import reverse

from core import sitemap_finder
from core.models import Page, Sitemap
from core.sitemap_finder import FinderInputError, find_sitemaps, normalize_host, parse_robots, resolve_public_address
from core.tests.test_public_seo import schemas

pytestmark = pytest.mark.django_db

PUBLIC_IP = "93.184.215.14"


@pytest.fixture(autouse=True)
def clear_cache():
    from core import views

    cache.clear()
    views._sitemap_finder_global.update(window=0, count=0)
    yield
    cache.clear()


def fake_fetcher(responses, calls=None):
    def fetcher(host, address, path, max_bytes, deadline):
        if calls is not None:
            calls.append((host, address, path, max_bytes))
        value = responses.get((host, path), (404, "", b""))
        if isinstance(value, Exception):
            raise value
        return value

    return fetcher


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("example.com", "example.com"),
        ("  https://Example.COM/some/page?x=1 ", "example.com"),
        ("http://www.example.co.uk", "www.example.co.uk"),
        ("example.com.", "example.com"),
        ("bücher.example", "xn--bcher-kva.example"),
    ],
)
def test_normalize_host_accepts_public_domains(raw, expected):
    assert normalize_host(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "localhost",
        "127.0.0.1",
        "http://[::1]/",
        "https://[abc",
        "http://[::1",
        "https://10.0.0.1/robots.txt",
        "example.com:8080",
        "https://user:pass@example.com",
        "ftp://example.com",
        "exa mple.com",
        "-bad-.com",
        "example.123",
        "a" * 400 + ".com",
    ],
)
def test_normalize_host_rejects_unsafe_or_invalid_input(raw):
    with pytest.raises(FinderInputError):
        normalize_host(raw)


@pytest.mark.parametrize("address", ["64:ff9b::7f00:1", "127.0.0.1", "10.1.2.3", "169.254.169.254", "192.168.0.5", "::1", "fd00::1", "100.64.0.1"])
def test_resolver_rejects_any_non_global_address(monkeypatch, address):
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    monkeypatch.setattr(
        sitemap_finder.socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (PUBLIC_IP, 443)),
            (family, socket.SOCK_STREAM, 6, "", (address, 443)),
        ],
    )
    with pytest.raises(FinderInputError):
        resolve_public_address("example.com")


def test_resolver_prefers_ipv4_public_address(monkeypatch):
    monkeypatch.setattr(
        sitemap_finder.socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2606:2800:21f:cb07:6820:80da:af6b:8b2c", 443, 0, 0)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (PUBLIC_IP, 443)),
        ],
    )
    assert resolve_public_address("example.com") == PUBLIC_IP


def test_resolver_reports_unknown_domain(monkeypatch):
    def fail(*args, **kwargs):
        raise socket.gaierror("not found")

    monkeypatch.setattr(sitemap_finder.socket, "getaddrinfo", fail)
    with pytest.raises(FinderInputError, match="could not be found"):
        resolve_public_address("missing.example")


def test_parse_robots_keeps_http_sitemap_lines_in_order():
    body = (
        b"User-agent: *\nDisallow: /admin\n"
        b"Sitemap: https://example.com/sitemap_index.xml\n"
        b"sitemap:https://cdn.example.net/news.xml # comment\n"
        b"SITEMAP: javascript:alert(1)\n"
        b"Sitemap: http://[x\n"
        b"Sitemap: https://example.com/sitemap_index.xml\n"
    )
    declared, truncated = parse_robots(body)
    assert declared == ["https://example.com/sitemap_index.xml", "https://cdn.example.net/news.xml"]
    assert truncated is False
    many = "".join(f"Sitemap: https://example.com/s{i}.xml\n" for i in range(25)).encode()
    declared, truncated = parse_robots(many)
    assert len(declared) == 20 and truncated is True


def test_find_sitemaps_reads_robots_and_classifies_common_paths():
    calls = []
    responses = {
        ("example.com", "/robots.txt"): (200, "", b"Sitemap: https://example.com/sitemap_index.xml\n"),
        ("example.com", "/sitemap.xml"): (301, "https://example.com/sitemap_index.xml", b""),
        ("example.com", "/sitemap_index.xml"): (200, "", b'<?xml version="1.0"?><sitemapindex xmlns="x">'),
        ("example.com", "/wp-sitemap.xml"): (200, "", b"<!doctype html><html>"),
    }
    result = find_sitemaps("example.com", resolver=lambda host: PUBLIC_IP, fetcher=fake_fetcher(responses, calls))
    assert result.declared == ["https://example.com/sitemap_index.xml"]
    assert [(p.url, p.outcome) for p in result.probes] == [
        ("https://example.com/sitemap.xml", "redirect"),
        ("https://example.com/sitemap_index.xml", "index"),
        ("https://example.com/wp-sitemap.xml", "not_sitemap"),
    ]
    assert result.probes[0].detail == "https://example.com/sitemap_index.xml"
    assert len(calls) == 4
    assert all(address == PUBLIC_IP for _, address, _, _ in calls)
    assert calls[0][3] == sitemap_finder.ROBOTS_MAX_BYTES
    assert all(call[3] == sitemap_finder.PROBE_MAX_BYTES for call in calls[1:])


def test_find_sitemaps_follows_only_apex_www_robots_redirect():
    resolved = []

    def resolver(host):
        resolved.append(host)
        return PUBLIC_IP

    responses = {
        ("example.com", "/robots.txt"): (301, "https://www.example.com/robots.txt", b""),
        ("www.example.com", "/robots.txt"): (200, "", b"Sitemap: https://www.example.com/sitemap.xml"),
        ("www.example.com", "/sitemap.xml"): (200, "", b"<urlset>"),
    }
    result = find_sitemaps("example.com", resolver=resolver, fetcher=fake_fetcher(responses))
    assert resolved == ["example.com", "www.example.com"]
    assert result.host == "www.example.com" and result.redirected_from == "example.com"
    assert result.probes[0].outcome == "urlset"

    calls = []
    responses = {("example.com", "/robots.txt"): (302, "https://evil.example/robots.txt", b"")}
    result = find_sitemaps("example.com", resolver=lambda host: PUBLIC_IP, fetcher=fake_fetcher(responses, calls))
    assert result.robots_outcome == "redirect" and result.host == "example.com"
    assert {host for host, _, _, _ in calls} == {"example.com"}


def test_find_sitemaps_reports_network_errors_and_budget():
    responses = {("example.com", "/robots.txt"): OSError("refused")}
    ticks = iter([0, 1, 100, 100, 100])
    result = find_sitemaps(
        "example.com",
        resolver=lambda host: PUBLIC_IP,
        fetcher=fake_fetcher(responses),
        clock=lambda: next(ticks),
    )
    assert result.robots_outcome == "error"
    assert len(result.probes) == 1 and result.budget_exhausted is True
    assert result.found_anything is False


def test_sitemap_finder_page_metadata_schema_and_links(client, settings):
    settings.SITE_URL = "https://canonical.example"
    path = reverse("sitemap_finder")
    assert path == "/tools/sitemap-finder"
    response = client.get(path)
    assert response.status_code == 200
    html = response.content.decode()
    assert f'<link rel="canonical" href="https://canonical.example{path}"' in html
    title = re.search(r"<title>(.*?)</title>", html).group(1)
    description = re.search(r'<meta name="description" content="(.*?)"', html).group(1)
    assert len(title) <= 60 and len(description) <= 155
    assert "noindex" not in html
    assert html.count("<h1") == 1
    data = schemas(response)
    assert data[0]["@type"] == "WebApplication" and data[0]["dateModified"] == "2026-12-09"
    assert data[1]["itemListElement"][-1]["item"] == "https://canonical.example" + path
    for source in ["/tools", "/", "/blog"]:
        assert f'href="{path}"' in client.get(source).content.decode()
    root = ElementTree.fromstring(client.get("/sitemap.xml").content)
    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    entries = {row.findtext("sm:loc", namespaces=ns): row.findtext("sm:lastmod", namespaces=ns) for row in root.findall("sm:url", ns)}
    matches = [value for url, value in entries.items() if url.endswith(path)]
    assert matches == ["2026-12-09"]


def test_sitemap_finder_post_renders_results_without_persisting_input(client, settings, monkeypatch):
    settings.POSTHOG_API_KEY = "synthetic-project-key"
    settings.SITE_URL = "http://testserver"
    responses = {
        ("example.com", "/robots.txt"): (200, "", b"Sitemap: https://example.com/post-sitemap.xml\n"),
        ("example.com", "/sitemap.xml"): (200, "", b"<urlset>"),
    }
    monkeypatch.setattr(
        "core.views.find_sitemaps",
        lambda raw: find_sitemaps(raw, resolver=lambda host: PUBLIC_IP, fetcher=fake_fetcher(responses)),
    )
    before = (Page.objects.count(), Sitemap.objects.count())
    response = client.post(reverse("sitemap_finder"), {"site": "example.com"})
    assert response.status_code == 200
    html = response.content.decode()
    assert "Results for example.com" in html
    assert "https://example.com/post-sitemap.xml" in html
    assert 'rel="nofollow noopener noreferrer"' in html
    assert "sitemap with page addresses" in html
    assert (Page.objects.count(), Sitemap.objects.count()) == before
    config = re.search(r'<script id="public-analytics-config" type="application/json">(.*?)</script>', html).group(1)
    assert "example.com" not in config
    assert config.count("/tools/sitemap-finder") == 1


def test_sitemap_finder_post_shows_input_errors(client, monkeypatch):
    def explode(*args, **kwargs):
        raise AssertionError("no network for invalid input")

    monkeypatch.setattr(sitemap_finder.socket, "getaddrinfo", explode)
    response = client.post(reverse("sitemap_finder"), {"site": "127.0.0.1"})
    assert response.status_code == 200
    assert "domain name rather than an IP address" in response.content.decode()


def test_sitemap_finder_is_rate_limited_per_client(client, monkeypatch):
    calls = []

    def fake(raw):
        calls.append(raw)
        raise FinderInputError("synthetic")

    monkeypatch.setattr("core.views.find_sitemaps", fake)
    for _ in range(12):
        assert client.post(reverse("sitemap_finder"), {"site": "example.com"}, REMOTE_ADDR="203.0.113.9").status_code == 200
    blocked = client.post(reverse("sitemap_finder"), {"site": "example.com"}, REMOTE_ADDR="203.0.113.9")
    assert blocked.status_code == 429
    assert "Too many lookups" in blocked.content.decode()
    assert len(calls) == 12
    assert client.post(reverse("sitemap_finder"), {"site": "example.com"}, REMOTE_ADDR="203.0.113.10").status_code == 200
    spoofed = client.post(
        reverse("sitemap_finder"),
        {"site": "example.com"},
        REMOTE_ADDR="10.0.0.2",
        HTTP_X_FORWARDED_FOR="198.51.100.77, 203.0.113.9",
    )
    assert spoofed.status_code == 429


def test_sitemap_finder_kill_switch_skips_outbound_lookup(client, settings, monkeypatch):
    settings.SITEMAP_FINDER_ENABLED = False
    calls = []
    monkeypatch.setattr("core.views.find_sitemaps", lambda raw: calls.append(raw))
    response = client.post(reverse("sitemap_finder"), {"site": "example.com"})
    assert response.status_code == 503
    assert "paused" in response.content.decode()
    assert calls == []
    assert client.get(reverse("sitemap_finder")).status_code == 200


def test_fetch_stops_slow_drip_reads_at_deadline(monkeypatch):
    fake_now = [1000.0]
    reads = []
    sent = {}

    class SlowResponse:
        status = 200
        headers = {}

        def read1(self, amt, decode_content=False):
            reads.append(amt)
            fake_now[0] += 3
            return b"x"

        def close(self):
            sent["response_closed"] = True

    class Socket:
        def shutdown(self, how):
            sent["shutdown"] = how

    class Connection:
        def __init__(self, address, **kwargs):
            sent["address"], sent["kwargs"] = address, kwargs
            self.sock = None

        def connect(self):
            self.sock = Socket()

        def request(self, method, path, **kwargs):
            sent["request"] = (method, path, kwargs)

        def getresponse(self):
            self.sock = None  # urllib3 drops conn.sock on Connection: close replies
            return SlowResponse()

        def close(self):
            sent["closed"] = True

    monkeypatch.setattr(sitemap_finder, "HTTPSConnection", Connection)
    status, _, body = sitemap_finder.fetch(
        "example.com", PUBLIC_IP, "/robots.txt", 1024, deadline=1010.0, clock=lambda: fake_now[0]
    )
    assert status == 200 and body == b"xxxx" and len(reads) == 4
    assert sent["address"] == PUBLIC_IP and sent["closed"] is True
    assert sent["kwargs"]["server_hostname"] == "example.com"
    assert sent["kwargs"]["assert_hostname"] == "example.com"
    assert sent["kwargs"]["cert_reqs"] == "CERT_REQUIRED"
    assert sent["request"][2]["headers"]["Host"] == "example.com"
    assert sent["kwargs"]["timeout"] <= sitemap_finder.SOCKET_TIMEOUT
    assert sent["response_closed"] is True
    with pytest.raises(TimeoutError):
        sitemap_finder.fetch("example.com", PUBLIC_IP, "/robots.txt", 1024, deadline=999.0, clock=lambda: 1000.0)


def test_watchdog_shuts_down_open_socket():
    class Socket:
        calls = []

        def shutdown(self, how):
            Socket.calls.append(how)

    class Conn:
        sock = Socket()

    sitemap_finder._abort_connection(Conn())
    sitemap_finder._abort_connection(type("Unconnected", (), {"sock": None})())
    held = Socket()
    sitemap_finder._abort_connection(type("Released", (), {"sock": None})(), {"sock": held})
    sitemap_finder._abort_connection(Conn(), {"sock": Conn.sock})
    assert Socket.calls == [socket.SHUT_RDWR] * 3
