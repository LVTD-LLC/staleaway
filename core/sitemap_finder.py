"""Bounded public sitemap lookup for the free sitemap finder tool.

The lookup only reads ``/robots.txt`` and three common sitemap paths over
HTTPS on a public domain. Every connection is pinned to an address that was
checked as globally routable, redirects are reported rather than followed
(apart from one apex/www hop for robots.txt), and responses are read with a
small byte cap. Entered domains are never logged or stored.
"""

import ipaddress
import re
import socket
import threading
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import certifi
import urllib3
import urllib3.connection

USER_AGENT = "Mozilla/5.0 (compatible; StaleawaySitemapFinder/1.0; +https://staleaway.com/tools/sitemap-finder)"
COMMON_PATHS = ("/sitemap.xml", "/sitemap_index.xml", "/wp-sitemap.xml")
ROBOTS_MAX_BYTES = 256 * 1024
PROBE_MAX_BYTES = 8 * 1024
MAX_DECLARED = 20
MAX_INPUT_LENGTH = 300
TOTAL_BUDGET_SECONDS = 12
SOCKET_TIMEOUT = 4.0
READ_CHUNK = 4096
# NAT64 and 6to4 prefixes can embed private IPv4 addresses.
BLOCKED_NETWORKS = (
    ipaddress.ip_network("64:ff9b::/96"),
    ipaddress.ip_network("64:ff9b:1::/48"),
    ipaddress.ip_network("2002::/16"),
)
LABEL_RE = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")
SITEMAP_LINE_RE = re.compile(r"^\s*sitemap\s*:\s*(\S+)", re.IGNORECASE)


class FinderInputError(Exception):
    """A user-facing reason the lookup could not start."""


@dataclass
class Probe:
    url: str
    outcome: str
    detail: str = ""

    @property
    def is_sitemap(self) -> bool:
        return self.outcome in {"urlset", "index"}


@dataclass
class Candidate:
    """One sitemap address to show the visitor. ``outcome`` is empty when it was not opened."""

    url: str
    declared: bool
    outcome: str = ""

    @property
    def compressed(self) -> bool:
        return self.url.lower().split("?")[0].endswith(".gz")

    @property
    def listable(self) -> bool:
        """Whether the content inventory tool would accept this address."""
        return self.outcome in {"", "urlset", "index", "error"} and _inventory_address(self.url) is not None


def _inventory_address(url: str) -> str | None:
    """The address the content inventory tool would request, or None if it refuses it."""
    from core.sitemap_inventory import normalize_sitemap_url  # imported late: that module imports this one

    try:
        return normalize_sitemap_url(url)[0]
    except FinderInputError:
        return None


@dataclass
class FinderResult:
    host: str
    robots_outcome: str
    robots_detail: str = ""
    declared: list[str] = field(default_factory=list)
    declared_truncated: bool = False
    probes: list[Probe] = field(default_factory=list)
    redirected_from: str = ""
    budget_exhausted: bool = False

    @property
    def found_probes(self) -> list[Probe]:
        return [probe for probe in self.probes if probe.is_sitemap]

    @property
    def candidates(self) -> list[Candidate]:
        """Each address once: the ones the site declares first, then files found at common addresses.

        Spellings that lead to the same request, such as http and https, count as one address.
        """
        outcomes = {probe.url: probe.outcome for probe in self.probes}
        found: dict[str, Candidate] = {}
        for url in self.declared:
            key = _inventory_address(url) or url
            found.setdefault(key, Candidate(url, declared=True, outcome=outcomes.get(key, "")))
        for probe in self.found_probes:
            found.setdefault(probe.url, Candidate(probe.url, declared=False, outcome=probe.outcome))
        return list(found.values())

    @property
    def any_listable(self) -> bool:
        return any(candidate.listable for candidate in self.candidates)

    @property
    def found_anything(self) -> bool:
        return bool(self.declared or self.found_probes)


def normalize_host(raw: str) -> str:
    value = (raw or "").strip()
    if not value:
        raise FinderInputError("Enter a website address, such as example.com.")
    if len(value) > MAX_INPUT_LENGTH or any(ord(char) < 33 for char in value):
        raise FinderInputError("Enter a single website address without spaces.")
    if "://" not in value:
        value = "https://" + value
    try:
        parts = urlsplit(value)
    except ValueError as error:
        raise FinderInputError("Enter a valid domain name, such as example.com.") from error
    if parts.scheme.lower() not in {"http", "https"}:
        raise FinderInputError("Enter a website address that starts with http or https.")
    try:
        port = parts.port
    except ValueError:
        port = -1
    if parts.username or parts.password or port is not None:
        raise FinderInputError("Enter the domain only, without a port or login details.")
    host = (parts.hostname or "").rstrip(".").lower()
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise FinderInputError("Enter a domain name rather than an IP address.")
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError as error:
        raise FinderInputError("Enter a valid domain name, such as example.com.") from error
    labels = host.split(".")
    if (
        len(host) > 253
        or len(labels) < 2
        or not all(LABEL_RE.match(label) for label in labels)
        or labels[-1].isdigit()
    ):
        raise FinderInputError("Enter a valid public domain name, such as example.com.")
    return host


DNS_TIMEOUT_MESSAGE = "That domain's address could not be looked up in time. Try again later."


def _getaddrinfo_within(host: str, deadline: float | None, clock) -> list:
    """Run getaddrinfo, giving up when the lookup deadline passes.

    ``getaddrinfo`` cannot be cancelled, so a slow resolver is left to finish on a
    daemon thread while the request thread returns inside the lookup budget.
    """
    if deadline is None:
        return socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    remaining = deadline - clock()
    if remaining <= 0:
        raise FinderInputError(DNS_TIMEOUT_MESSAGE)
    box: dict = {}

    def work():
        try:
            box["infos"] = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        except BaseException as error:  # noqa: BLE001 - re-raised on the request thread
            box["error"] = error

    worker = threading.Thread(target=work, daemon=True)
    worker.start()
    worker.join(remaining)
    if worker.is_alive():
        raise FinderInputError(DNS_TIMEOUT_MESSAGE)
    if "error" in box:
        raise box["error"]
    return box["infos"]


def resolve_public_address(host: str, deadline: float | None = None, clock=time.monotonic) -> str:
    try:
        infos = _getaddrinfo_within(host, deadline, clock)
    except (socket.gaierror, UnicodeError) as error:
        raise FinderInputError("That domain could not be found. Check the spelling and try again.") from error
    addresses = []
    for info in infos:
        address = ipaddress.ip_address(info[4][0].split("%")[0])
        if not address.is_global or any(address in network for network in BLOCKED_NETWORKS):
            raise FinderInputError("That domain does not point to a public internet address.")
        addresses.append(address)
    if not addresses:
        raise FinderInputError("That domain could not be found. Check the spelling and try again.")
    addresses.sort(key=lambda address: address.version)
    return str(addresses[0])


HTTPSConnection = urllib3.connection.HTTPSConnection


def _abort_connection(conn, held: dict | None = None) -> None:
    """Shut down the live socket, including one captured before getresponse()."""
    for sock in {id(s): s for s in (getattr(conn, "sock", None), (held or {}).get("sock")) if s is not None}.values():
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


DEFAULT_ACCEPT = "text/plain, application/xml, text/xml;q=0.9, */*;q=0.1"
RETURNED_HEADERS = ("Location", "Last-Modified", "Content-Type", "Content-Encoding")


def fetch(
    host: str, address: str, path: str, max_bytes: int, deadline: float, clock=time.monotonic
) -> tuple[int, str, bytes]:
    """GET one path from a pinned public address; return (status, location, body)."""
    status, headers, body = fetch_with_headers(host, address, path, max_bytes, deadline, clock=clock)
    return status, headers["Location"], body


def fetch_with_headers(
    host: str,
    address: str,
    path: str,
    max_bytes: int,
    deadline: float,
    clock=time.monotonic,
    accept: str = DEFAULT_ACCEPT,
) -> tuple[int, dict[str, str], bytes]:
    """GET one path from a pinned public address; never follow redirects.

    A watchdog shuts the socket down at the monotonic ``deadline`` and body reads
    stop at ``max_bytes`` or the deadline, so a slow-drip server cannot hold a
    worker thread for longer than the remaining lookup budget.
    """
    remaining = deadline - clock()
    if remaining <= 0:
        raise TimeoutError("lookup budget exhausted")
    conn = HTTPSConnection(
        address,
        port=443,
        timeout=min(SOCKET_TIMEOUT, remaining),
        server_hostname=host,
        assert_hostname=host,
        cert_reqs="CERT_REQUIRED",
        ca_certs=certifi.where(),
    )
    held: dict = {"sock": None}
    response = None
    watchdog = threading.Timer(remaining, _abort_connection, args=(conn, held))
    watchdog.daemon = True
    watchdog.start()
    try:
        conn.connect()
        held["sock"] = conn.sock
        conn.request(
            "GET",
            path,
            headers={
                "Host": host,
                "User-Agent": USER_AGENT,
                "Accept": accept,
                "Accept-Encoding": "identity",
            },
            preload_content=False,
            decode_content=False,
        )
        response = conn.getresponse()
        chunks: list[bytes] = []
        size = 0
        while response.status == 200 and size < max_bytes and clock() < deadline:
            chunk = response.read1(min(READ_CHUNK, max_bytes - size), decode_content=False)
            if not chunk:
                break
            chunks.append(chunk)
            size += len(chunk)
        if response.status == 200 and size < max_bytes:
            declared_length = str(response.headers.get("Content-Length", "")).strip()
            if clock() >= deadline or (declared_length.isdigit() and size < int(declared_length)):
                # A body cut off by the deadline or watchdog is not a definite answer.
                raise TimeoutError("response ended before it was complete")
        headers = {name: str(response.headers.get(name) or "") for name in RETURNED_HEADERS}
        return response.status, headers, b"".join(chunks)
    finally:
        watchdog.cancel()
        if response is not None:
            response.close()
        conn.close()


def _clean_location(location: str) -> str:
    location = location.strip()
    if len(location) > 300 or any(ord(char) < 32 for char in location):
        return ""
    return location


def _classify(status: int, location: str, body: bytes) -> tuple[str, str]:
    if status in {301, 302, 303, 307, 308}:
        return "redirect", _clean_location(location)
    if status in {404, 410}:
        return "missing", ""
    if status != 200:
        return "error", f"HTTP {status}"
    head = body.decode("utf-8", errors="replace").lower()
    if "<urlset" in head:
        return "urlset", ""
    if "<sitemapindex" in head:
        return "index", ""
    return "not_sitemap", ""


def parse_robots(body: bytes) -> tuple[list[str], bool]:
    declared: list[str] = []
    truncated = False
    for line in body.decode("utf-8", errors="replace").splitlines():
        match = SITEMAP_LINE_RE.match(line)
        if not match:
            continue
        url = match.group(1)
        try:
            scheme = urlsplit(url).scheme.lower()
        except ValueError:
            continue
        if scheme not in {"http", "https"} or len(url) > 2048 or url in declared:
            continue
        if len(declared) >= MAX_DECLARED:
            truncated = True
            break
        declared.append(url)
    return declared, truncated


def _www_counterpart(host: str, location: str) -> str:
    try:
        parts = urlsplit(location)
        target = (parts.hostname or "").rstrip(".").lower()
        port = parts.port
    except ValueError:
        return ""
    if parts.scheme.lower() != "https" or parts.path != "/robots.txt" or port:
        return ""
    if target == f"www.{host}" or (host.startswith("www.") and target == host[4:]):
        return target
    return ""


def find_sitemaps(raw_input: str, *, resolver=None, fetcher=None, clock=time.monotonic) -> FinderResult:
    fetcher = fetcher or fetch
    host = normalize_host(raw_input)
    started = clock()
    deadline = started + TOTAL_BUDGET_SECONDS
    if resolver is None:

        def resolver(name):
            return resolve_public_address(name, deadline=deadline, clock=clock)

    address = resolver(host)
    result = FinderResult(host=host, robots_outcome="error")

    def run_robots():
        try:
            status, location, body = fetcher(result.host, address, "/robots.txt", ROBOTS_MAX_BYTES, deadline)
        except Exception:  # noqa: BLE001 - every network failure is reported the same way
            return "error", "", b""
        outcome, detail = _classify(status, location, b"")
        if status == 200:
            return "found", "", body
        return outcome, detail, b""

    outcome, detail, body = run_robots()
    if outcome == "redirect":
        counterpart = _www_counterpart(result.host, detail)
        if counterpart:
            result.redirected_from = result.host
            result.host = counterpart
            address = resolver(counterpart)
            outcome, detail, body = run_robots()
    result.robots_outcome, result.robots_detail = outcome, detail
    if outcome == "found":
        result.declared, result.declared_truncated = parse_robots(body)

    for path in COMMON_PATHS:
        if clock() >= deadline:
            result.budget_exhausted = True
            break
        url = f"https://{result.host}{path}"
        try:
            status, location, probe_body = fetcher(result.host, address, path, PROBE_MAX_BYTES, deadline)
        except Exception:  # noqa: BLE001
            result.probes.append(Probe(url=url, outcome="error", detail="No complete response"))
            continue
        probe_outcome, probe_detail = _classify(status, location, probe_body)
        result.probes.append(Probe(url=url, outcome=probe_outcome, detail=probe_detail))
    return result
