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

from core.sitemap_finder import FinderInputError, fetch, normalize_host, resolve_public_address

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_CHILDREN = 10
MAX_ENTRIES = 2000
MAX_URL_LENGTH = 2048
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
    host = normalize_host(value)
    if "://" not in value:
        value = "https://" + value
    parts = urlsplit(value)
    path = parts.path or ""
    if path in {"", "/"}:
        raise FinderInputError(
            "Enter the full sitemap address, such as https://example.com/sitemap.xml. "
            "Not sure what it is? Use the sitemap finder first."
        )
    if path.lower().endswith(".gz"):
        raise FinderInputError("Compressed .gz sitemaps cannot be read here. Enter an uncompressed XML sitemap.")
    request_path = path + (f"?{parts.query}" if parts.query else "")
    if len(request_path) > MAX_URL_LENGTH or any(ord(char) < 33 for char in request_path):
        raise FinderInputError("Enter a single sitemap address without spaces.")
    return f"https://{host}{request_path}", host, request_path


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def parse_sitemap(body: bytes) -> tuple[str, list[tuple[str, str]]]:
    """Return (root_type, [(loc, lastmod)]) or raise ValueError for unusable XML."""
    head = body[:4096].lower()
    if b"<!doctype" in head or b"<!entity" in body.lower():
        raise ValueError("document type declarations are not accepted")
    root = ET.fromstring(body)
    root_type = _local(root.tag)
    if root_type not in {"urlset", "sitemapindex"}:
        raise ValueError("not a sitemap")
    child_name = "url" if root_type == "urlset" else "sitemap"
    items: list[tuple[str, str]] = []
    for element in root:
        if _local(element.tag) != child_name:
            continue
        loc = lastmod = ""
        for part in element:
            name = _local(part.tag)
            if name == "loc":
                loc = (part.text or "").strip()
            elif name == "lastmod":
                lastmod = (part.text or "").strip()[:40]
        if loc:
            items.append((loc, lastmod))
    return root_type, items


def _is_page_url(url: str) -> bool:
    if len(url) > MAX_URL_LENGTH or any(ord(char) < 32 for char in url):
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


def build_inventory(raw_input: str, *, resolver=None, fetcher=None, clock=time.monotonic, today=None) -> InventoryResult:
    fetcher = fetcher or fetch
    sitemap_url, host, path = normalize_sitemap_url(raw_input)
    deadline = clock() + TOTAL_BUDGET_SECONDS
    if resolver is None:

        def resolver(name):
            return resolve_public_address(name, deadline=deadline, clock=clock)

    address = resolver(host)
    result = InventoryResult(sitemap_url=sitemap_url, host=host, today=today or date.today())
    seen: set[str] = set()

    def read(url: str, request_path: str) -> tuple[SitemapFile, str, list]:
        try:
            status, location, body = fetcher(host, address, request_path, MAX_FILE_BYTES, deadline)
        except Exception:  # noqa: BLE001 - every network failure is reported the same way
            return SitemapFile(url=url, outcome="error", detail="No complete response"), "", []
        if status in {301, 302, 303, 307, 308}:
            location = location.strip()
            safe = location if len(location) <= 300 and all(ord(c) >= 32 for c in location) else ""
            return SitemapFile(url=url, outcome="redirect", detail=safe), "", []
        if status in {404, 410}:
            return SitemapFile(url=url, outcome="missing"), "", []
        if status != 200:
            return SitemapFile(url=url, outcome="error", detail=f"HTTP {status}"), "", []
        if len(body) >= MAX_FILE_BYTES:
            return SitemapFile(url=url, outcome="too_large"), "", []
        try:
            root_type, items = parse_sitemap(body)
        except (ET.ParseError, ValueError):
            return SitemapFile(url=url, outcome="not_sitemap"), "", []
        return SitemapFile(url=url, outcome=root_type if root_type == "urlset" else "index"), root_type, items

    def add_pages(record: SitemapFile, items: list) -> None:
        for loc, lastmod in items:
            if not _is_page_url(loc) or loc in seen:
                continue
            if len(result.entries) >= MAX_ENTRIES:
                result.entries_truncated = True
                return
            seen.add(loc)
            result.entries.append(InventoryEntry(url=loc, lastmod=lastmod, lastmod_date=parse_lastmod(lastmod)))
            record.page_count += 1

    record, root_type, items = read(sitemap_url, path)
    result.root_type = root_type
    result.files.append(record)
    if root_type == "urlset":
        add_pages(record, items)
    elif root_type == "sitemapindex":
        children = []
        for loc, _ in items:
            child_path = _same_host_path(loc, host)
            if not child_path:
                result.other_host_children += 1
            elif loc not in {child for child, _ in children}:
                children.append((loc, child_path))
        result.children_not_opened = max(0, len(children) - MAX_CHILDREN)
        for loc, child_path in children[:MAX_CHILDREN]:
            if clock() >= deadline:
                result.budget_exhausted = True
                result.children_not_opened += 1
                continue
            child, child_type, child_items = read(loc, child_path)
            if child_type == "sitemapindex":
                child.outcome = "nested_index"
            result.files.append(child)
            if child_type == "urlset":
                add_pages(child, child_items)
            if result.entries_truncated:
                remaining = len(children[:MAX_CHILDREN]) - (children.index((loc, child_path)) + 1)
                result.children_not_opened += remaining
                break
    return result


def inventory_outcome(result) -> str:
    """Fixed outcome class for anonymous analytics; never site details or counts."""
    if not isinstance(result, InventoryResult):
        return "incomplete"
    if not result.entries:
        return "not_found" if result.files and result.files[0].outcome in {"missing", "not_sitemap"} else "incomplete"
    return "found" if result.complete else "partial"
