"""Bounded public sitemap reader for the free content inventory tool.

Reads one public HTTPS sitemap and, for a sitemap index, a few child sitemaps on
the same host. It reuses the sitemap finder's pinned-address fetch, so every
request goes to an address checked as globally routable, redirects are reported
rather than followed and bodies are read with a byte cap. Entered addresses and
the listed page URLs are never logged, stored or sent to analytics.
"""

import csv
import io
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import date
from urllib.parse import urlsplit

from core.sitemap_finder import (
    FinderInputError,
    fetch,
    find_sitemaps,
    normalize_host,
    resolve_public_address,
)

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_CHILDREN = 10
MAX_ENTRIES = 2000
MAX_URL_LENGTH = 2048
MAX_PAGE_URL_LENGTH = 1000
MAX_INDEX_CHILDREN_READ = 1000
TOTAL_BUDGET_SECONDS = 15
RECENT_DAYS = 180
OLD_DAYS = 365
CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


@dataclass
class InventoryEntry:
    url: str
    lastmod: str = ""
    lastmod_date: date | None = None


@dataclass
class SitemapFile:
    url: str
    outcome: str
    detail: str = ""
    page_count: int = 0


@dataclass
class InventoryResult:
    sitemap_url: str
    host: str
    root_type: str = ""
    files: list[SitemapFile] = field(default_factory=list)
    entries: list[InventoryEntry] = field(default_factory=list)
    entries_truncated: bool = False
    children_not_opened: int = 0
    index_truncated: bool = False
    skipped_entries: int = 0
    other_host_children: int = 0
    budget_exhausted: bool = False
    today: date = field(default_factory=date.today)

    @property
    def complete(self) -> bool:
        return (
            bool(self.files)
            and all(item.outcome in {"urlset", "index"} for item in self.files)
            and not self.entries_truncated
            and not self.children_not_opened
            and not self.index_truncated
            and not self.other_host_children
            and not self.budget_exhausted
        )

    def age_counts(self) -> dict:
        counts = {"recent": 0, "middle": 0, "old": 0, "undated": 0}
        for entry in self.entries:
            if entry.lastmod_date is None:
                counts["undated"] += 1
                continue
            age = (self.today - entry.lastmod_date).days
            if age <= RECENT_DAYS:
                counts["recent"] += 1
            elif age <= OLD_DAYS:
                counts["middle"] += 1
            else:
                counts["old"] += 1
        return counts

    def sorted_entries(self) -> list[InventoryEntry]:
        """Oldest stated update first; pages without a usable lastmod last."""
        dated = sorted((e for e in self.entries if e.lastmod_date), key=lambda e: (e.lastmod_date, e.url))
        return dated + [e for e in self.entries if e.lastmod_date is None]

    def to_csv(self) -> str:
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(["url", "sitemap_lastmod", "days_since_lastmod", "owner", "review_action", "notes"])
        for entry in self.sorted_entries():
            days = (self.today - entry.lastmod_date).days if entry.lastmod_date else ""
            writer.writerow([_csv_safe(entry.url), _csv_safe(entry.lastmod), days, "", "", ""])
        return buffer.getvalue()


def _csv_safe(value: str) -> str:
    return "'" + value if value.startswith(CSV_FORMULA_PREFIXES) else value


def parse_lastmod(value: str) -> date | None:
    value = (value or "").strip()
    if len(value) < 10:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def normalize_sitemap_url(raw: str) -> tuple[str, str, str]:
    """Return (url, host, path_with_query) for a public HTTPS sitemap address."""
    value = (raw or "").strip()
    if not value:
        raise FinderInputError("Enter a sitemap address, such as https://example.com/sitemap.xml.")
    if len(value) > MAX_URL_LENGTH + 300:
        raise FinderInputError("That sitemap address is too long.")
    if any(ord(char) < 33 for char in value):
        raise FinderInputError("Enter a single sitemap address without spaces.")
    if "://" not in value:
        value = "https://" + value
    try:
        parts = urlsplit(value)
    except ValueError as error:
        raise FinderInputError("Enter a valid sitemap address, such as https://example.com/sitemap.xml.") from error
    host = normalize_host(f"{parts.scheme}://{parts.netloc}")
    path = parts.path or ""
    if path in {"", "/"}:
        raise FinderInputError(
            "Enter the full sitemap address, such as https://example.com/sitemap.xml. "
            "Not sure what it is? Use the sitemap finder first."
        )
    if path.lower().endswith(".gz"):
        raise FinderInputError("Compressed .gz sitemaps cannot be read here. Enter an uncompressed XML sitemap.")
    request_path = path + (f"?{parts.query}" if parts.query else "")
    if len(request_path) > MAX_URL_LENGTH:
        raise FinderInputError("That sitemap address is too long.")
    return f"https://{host}{request_path}", host, request_path


def sitemap_address(raw: str, *, finder=None) -> tuple[str, list[str]]:
    """Accept a sitemap address or a plain website; return the sitemap to read and the others it has."""
    value = (raw or "").strip()
    if not value:
        raise FinderInputError("Enter a website or sitemap address, such as example.com.")
    try:
        path = urlsplit(value if "://" in value else "https://" + value).path
    except ValueError as error:
        raise FinderInputError("Enter a valid website or sitemap address, such as example.com.") from error
    if path not in {"", "/"}:
        return normalize_sitemap_url(value)[0], []
    host = normalize_host(value)
    found = (finder or find_sitemaps)(host)
    site = host.removeprefix("www.")
    usable = []
    for item in found.candidates:
        if not item.listable:
            continue
        address, item_host, _ = normalize_sitemap_url(item.url)
        # A site can name a sitemap on somebody else's domain. List only the site that was entered.
        if item_host.removeprefix("www.") == site:
            usable.append((item.outcome == "error", address))
    # The ones the site names come first. One that just failed to open is the last choice.
    usable.sort(key=lambda pair: pair[0])
    if not usable:
        raise FinderInputError(_no_sitemap_message(found))
    return usable[0][1], [address for _, address in usable[1:]]


def _no_sitemap_message(found) -> str:
    """Say "not found" only when the site answered every question."""
    outcomes = {found.robots_outcome, *(probe.outcome for probe in found.probes)}
    if found.declared:
        return (
            "The site names a sitemap that this tool cannot read, for example a compressed file or one on "
            "another domain. Use the sitemap finder to see its address."
        )
    if "redirect" in outcomes:
        return "The site sends sitemap requests to another address. Enter the website or sitemap address it leads to."
    if found.budget_exhausted or not outcomes <= {"found", "missing", "not_sitemap"}:
        return "The site did not answer all requests, so its sitemap could not be found. Try again, or enter the sitemap address."
    return (
        "No sitemap was found for that website, so its pages cannot be listed. "
        "If you know the sitemap address, enter it instead."
    )


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def parse_sitemap(body: bytes, limit: int = 0) -> tuple[str, list[tuple[str, str]], bool]:
    """Return (root_type, [(loc, lastmod)], truncated) or raise ValueError for unusable XML.

    Streams the document and clears each element, stopping after ``limit`` items,
    so a large file never becomes a full in-memory tree.
    """
    if body.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\x00" in body[:200]:
        raise ValueError("only UTF-8 sitemaps are read")
    lowered = body.lower()
    if b"<!doctype" in lowered or b"<!entity" in lowered:
        raise ValueError("document type declarations are not accepted")
    root_type = ""
    child_name = ""
    items: list[tuple[str, str]] = []
    loc = lastmod = ""
    depth = 0
    for event, element in ET.iterparse(io.BytesIO(body), events=("start", "end")):
        name = _local(element.tag)
        if event == "start":
            depth += 1
            if depth == 1:
                root_type = name
                if root_type not in {"urlset", "sitemapindex"}:
                    raise ValueError("not a sitemap")
                child_name = "url" if root_type == "urlset" else "sitemap"
            continue
        depth -= 1
        if depth == 2 and name == "loc":
            loc = (element.text or "").strip()
        elif depth == 2 and name == "lastmod":
            lastmod = (element.text or "").strip()[:40]
        elif depth == 1:
            if name == child_name and loc:
                items.append((loc, lastmod))
                if limit and len(items) >= limit:
                    return root_type, items, True
            loc = lastmod = ""
            element.clear()
    if not root_type:
        raise ValueError("not a sitemap")
    return root_type, items, False


def _is_page_url(url: str) -> bool:
    if len(url) > MAX_PAGE_URL_LENGTH or any(ord(char) < 32 for char in url):
        return False
    try:
        return urlsplit(url).scheme.lower() in {"http", "https"}
    except ValueError:
        return False


def _same_host_path(url: str, host: str) -> str:
    try:
        parts = urlsplit(url)
        if parts.scheme.lower() != "https" or parts.port or parts.username or parts.password:
            return ""
        if (parts.hostname or "").rstrip(".").lower() != host or not parts.path:
            return ""
    except ValueError:
        return ""
    path = parts.path + (f"?{parts.query}" if parts.query else "")
    if len(path) > MAX_URL_LENGTH or any(ord(char) < 33 for char in path):
        return ""
    return path


def build_inventory(
    raw_input: str, *, resolver=None, fetcher=None, clock=time.monotonic, today=None, deadline=None, stop_when=None
) -> InventoryResult:
    fetcher = fetcher or fetch
    sitemap_url, host, path = normalize_sitemap_url(raw_input)
    if deadline is None:
        deadline = clock() + TOTAL_BUDGET_SECONDS
    if resolver is None:

        def resolver(name):
            return resolve_public_address(name, deadline=deadline, clock=clock)

    address = resolver(host)
    result = InventoryResult(sitemap_url=sitemap_url, host=host, today=today or date.today())
    seen: set[str] = set()

    def read(url: str, request_path: str) -> tuple[SitemapFile, str, list, bool]:
        try:
            status, location, body = fetcher(host, address, request_path, MAX_FILE_BYTES, deadline)
        except Exception:  # noqa: BLE001 - every network failure is reported the same way
            return SitemapFile(url=url, outcome="error", detail="No complete response"), "", [], False
        if status in {301, 302, 303, 307, 308}:
            location = location.strip()
            safe = location if len(location) <= 300 and all(ord(c) >= 32 for c in location) else ""
            return SitemapFile(url=url, outcome="redirect", detail=safe), "", [], False
        if status in {404, 410}:
            return SitemapFile(url=url, outcome="missing"), "", [], False
        if status != 200:
            return SitemapFile(url=url, outcome="error", detail=f"HTTP {status}"), "", [], False
        if len(body) >= MAX_FILE_BYTES:
            return SitemapFile(url=url, outcome="too_large"), "", [], False
        try:
            root_type, items, truncated = parse_sitemap(body, limit=MAX_ENTRIES * 2 + MAX_INDEX_CHILDREN_READ)
        except (ET.ParseError, ValueError):
            return SitemapFile(url=url, outcome="not_sitemap"), "", [], False
        record = SitemapFile(url=url, outcome=root_type if root_type == "urlset" else "index")
        return record, root_type, items, truncated

    def add_pages(record: SitemapFile, items: list) -> None:
        for loc, lastmod in items:
            if loc in seen:
                continue
            if not _is_page_url(loc):
                result.skipped_entries += 1
                continue
            if len(result.entries) >= MAX_ENTRIES:
                result.entries_truncated = True
                return
            seen.add(loc)
            stated = parse_lastmod(lastmod)
            if stated and stated > result.today:
                stated = None  # a future date is not a usable signal
            result.entries.append(InventoryEntry(url=loc, lastmod=lastmod, lastmod_date=stated))
            record.page_count += 1

    record, root_type, items, truncated = read(sitemap_url, path)
    result.root_type = root_type
    result.files.append(record)
    if root_type == "urlset":
        add_pages(record, items)
        if truncated and not result.entries_truncated:
            result.entries_truncated = True
    elif root_type == "sitemapindex":
        result.index_truncated = truncated
        children: list[tuple[str, str]] = []
        seen_children: set[str] = set()
        for loc, _ in items:
            if loc in seen_children:
                continue
            seen_children.add(loc)
            child_path = _same_host_path(loc, host)
            if not child_path:
                result.other_host_children += 1
            else:
                children.append((loc, child_path))
        result.children_not_opened = max(0, len(children) - MAX_CHILDREN)
        for position, (loc, child_path) in enumerate(children[:MAX_CHILDREN]):
            if clock() >= deadline:
                result.budget_exhausted = True
                result.children_not_opened += 1
                continue
            child, child_type, child_items, child_truncated = read(loc, child_path)
            if child_type == "sitemapindex":
                child.outcome = "nested_index"
            result.files.append(child)
            if child_type == "urlset":
                add_pages(child, child_items)
                if child_truncated:
                    result.entries_truncated = True
            found = stop_when is not None and any(stop_when(item.url) for item in result.entries[-child.page_count :])
            if result.entries_truncated or (found and child.page_count):
                result.children_not_opened += len(children[:MAX_CHILDREN]) - (position + 1)
                break
    return result


def inventory_outcome(result) -> str:
    """Fixed outcome class for anonymous analytics; never site details or counts."""
    if not isinstance(result, InventoryResult):
        return "incomplete"
    if not result.entries:
        return "not_found" if result.files and result.files[0].outcome in {"missing", "not_sitemap"} else "incomplete"
    return "found" if result.complete else "partial"
