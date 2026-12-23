"""Bounded lookup of the dates one public page states about itself.

Reads one public HTTPS page and its site's sitemap, then lists every date the
site publishes for that page: structured data, meta tags, visible "Last updated"
text, the sitemap ``lastmod`` and the ``Last-Modified`` response header. It uses
the sitemap finder's pinned-address fetch. The entered address and the dates are
never logged, stored or sent to analytics.

Markup is scanned with linear regular expressions rather than an HTML parser, so
a hostile page cannot make the scan slow.
"""

import html
import json
import re
import time
import zlib
from collections import deque
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from itertools import islice
from urllib.parse import quote, unquote, urljoin, urlsplit

from core.sitemap_finder import (
    ROBOTS_MAX_BYTES,
    FinderInputError,
    _clean_location,
    fetch,
    fetch_with_headers,
    normalize_host,
    parse_robots,
    resolve_public_address,
)
from core.sitemap_inventory import _same_host_path, build_inventory

PAGE_MAX_BYTES = 1024 * 1024
MAX_INPUT_LENGTH = 2100
MAX_REDIRECTS = 3
TOTAL_BUDGET_SECONDS = 15
PAGE_BUDGET_SECONDS = 8
MAX_JSON_LD_BLOCKS = 30
MAX_JSON_LD_LENGTH = 200_000
MAX_JSON_LD_NODES = 200
MAX_JSON_LD_STEPS = 2000
MAX_DATE_TAGS = 500
MAX_TAG_LENGTH = 1000
MAX_ROWS_PER_SOURCE = 3
# A header this close to the check was written for the request, not for an edit.
HEADER_AT_REQUEST = timedelta(minutes=10)
SHARED_DATE_MIN_PAGES = 10
SHARED_DATE_RATIO = 0.9
DISAGREE_DAYS = 7
# Earlier dates are placeholders such as 1970-01-01, not edits.
EARLIEST_DAY = date(1995, 1, 1)
HEADER_SOURCE = "Last-Modified response header"
PAGE_ACCEPT = "text/html, application/xhtml+xml, */*;q=0.1"
REDIRECT_STATUSES = {301, 302, 303, 307, 308}

# Tag patterns stop at the next angle bracket, which keeps them linear.
COMMENT_OR_SCRIPT_RE = re.compile(r"<!--|<script\b([^<>]*)>", re.IGNORECASE)
SCRIPT_CLOSE_RE = re.compile(r"</script", re.IGNORECASE)
STYLE_OPEN_RE = re.compile(r"<style\b[^<>]*>", re.IGNORECASE)
STYLE_CLOSE_RE = re.compile(r"</style", re.IGNORECASE)
DATE_TAG_RE = re.compile(r"<(meta|time)\b([^<>]*)>", re.IGNORECASE)
ANY_TAG_RE = re.compile(r"<[^<>]*>")
INLINE_TAG_RE = re.compile(
    r"</?(?:a|abbr|b|bdi|cite|code|em|font|i|mark|small|span|strong|time|u|wbr)(?:\s[^<>]*)?>", re.IGNORECASE
)
# Python refuses to read very long digit runs, and no real entity has one.
LONG_ENTITY_RE = re.compile(r"&#[xX]?[0-9a-fA-F]{9,};?")
# The page names its own charset, and some Python codecs are slow or raise. Allow web charsets only.
CHARSET_RE = re.compile(
    r"^(?:utf-?8|us-ascii|iso-8859-\d{1,2}|windows-(?:125\d|874)|koi8-[ru]|shift_jis|euc-(?:jp|kr)|gb2312|gbk|gb18030|big5)$",
    re.IGNORECASE,
)
ATTRIBUTE_RE = re.compile(r"""([a-zA-Z][a-zA-Z:_-]{0,40})\s?=\s?(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))""")
TYPE_RE = re.compile(r"^[A-Za-z]{1,40}$")

MONTHS = {
    name: number
    for number, name in enumerate(
        ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), start=1
    )
}
MONTH_PATTERN = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
    r"sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
)
MONTH_FIRST_RE = re.compile(rf"^({MONTH_PATTERN}) (\d{{1,2}})(?:st|nd|rd|th)?,? (\d{{4}})", re.IGNORECASE)
DAY_FIRST_RE = re.compile(rf"^(\d{{1,2}})(?:st|nd|rd|th)? ({MONTH_PATTERN}),? (\d{{4}})", re.IGNORECASE)
# The phrase must open a line, follow a separator or end a byline, never sit inside a sentence.
LABEL_PATTERN = r"(?:last )?(?:updated|modified|edited)(?: on)? ?:?"
VISIBLE_LABEL_RE = re.compile(rf"^(?:(?:page|article|post|content) )?{LABEL_PATTERN}$", re.IGNORECASE)
VISIBLE_RE = re.compile(
    rf"(?:^|[·|•(] ?|^(?:by|published|posted|written)\b[^\n]{{0,120}}?[.,–—] ?)(?:(?:this|the) )?(?:(?:web ?)?(?:page|article|post|content|guide|document) )?(?:was |is )?"
    rf"{LABEL_PATTERN} ?"
    rf"(\d{{4}}-\d{{2}}-\d{{2}}|{MONTH_PATTERN} \d{{1,2}}(?:st|nd|rd|th)?,? \d{{4}}"
    rf"|\d{{1,2}}(?:st|nd|rd|th)? {MONTH_PATTERN},? \d{{4}})",
    re.IGNORECASE | re.MULTILINE,
)

META_UPDATED = {
    "article:modified_time",
    "og:updated_time",
    "last-modified",
    "last_modified",
    "dcterms.modified",
    "dc.date.modified",
}
META_PUBLISHED = {"article:published_time", "dcterms.issued", "dc.date.issued"}


@dataclass
class DateSignal:
    source: str
    kind: str  # "updated" or "published"
    stated: str
    day: date | None
    caution: str = ""

    @property
    def usable(self) -> bool:
        return self.day is not None and not self.caution


@dataclass
class PageDatesResult:
    url: str
    host: str
    today: date
    page_outcome: str = "error"  # read, not_html, missing, redirect, error
    page_detail: str = ""
    redirected_from: str = ""
    page_truncated: bool = False
    signals: list[DateSignal] = field(default_factory=list)
    sitemap_outcome: str = "not_checked"  # listed, listed_undated, not_listed, not_listed_partial, unreadable
    sitemap_url: str = ""

    @property
    def best(self) -> DateSignal | None:
        """The first usable update date; signals are kept in order of directness."""
        return next((item for item in self.signals if item.kind == "updated" and item.usable), None)

    @property
    def published(self) -> DateSignal | None:
        return next((item for item in self.signals if item.kind == "published" and item.usable), None)

    @property
    def days_ago(self) -> int:
        return max(0, (self.today - self.best.day).days) if self.best else 0

    @property
    def disagreeing(self) -> list[DateSignal]:
        best = self.best
        if not best:
            return []
        return [
            item
            for item in self.signals
            if item.kind == "updated" and item.usable and abs((item.day - best.day).days) > DISAGREE_DAYS
        ]

    @property
    def header_only(self) -> bool:
        best = self.best
        return bool(best) and best.source == HEADER_SOURCE

    @property
    def archive_url(self) -> str:
        return "https://web.archive.org/web/*/" + self.url


def normalize_page_url(raw: str) -> tuple[str, str]:
    """Return (host, path_with_query) for a public page address."""
    value = (raw or "").strip()
    if not value:
        raise FinderInputError("Enter a page address, such as https://example.com/about.")
    if len(value) > MAX_INPUT_LENGTH:
        raise FinderInputError("That page address is too long.")
    if any(ord(char) < 33 for char in value):
        raise FinderInputError("Enter a single page address without spaces.")
    if "://" not in value:
        value = "https://" + value
    try:
        parts = urlsplit(value)
    except ValueError as error:
        raise FinderInputError("Enter a valid page address, such as https://example.com/about.") from error
    host = normalize_host(f"{parts.scheme}://{parts.netloc}")
    return host, _request_path(parts)


def _request_path(parts) -> str:
    path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=~-._")
    if not path.startswith("/"):
        path = "/" + path
    if parts.query:
        path += "?" + quote(parts.query, safe="/?%:@!$&'()*+,;=~-._[]")
    return path


def parse_date(value: str) -> date | None:
    """Read ISO, HTTP and unambiguous month-name dates; never guess 03/04/2026."""
    value = " ".join((value or "").split())[:80]
    try:
        if re.match(r"^\d{4}-\d{2}-\d{2}", value):
            return date.fromisoformat(value[:10])
        if re.match(r"^\d{8}(?:T|$)", value):
            return date(int(value[:4]), int(value[4:6]), int(value[6:8]))
        if match := MONTH_FIRST_RE.match(value):
            return date(int(match[3]), MONTHS[match[1][:3].lower()], int(match[2]))
        if match := DAY_FIRST_RE.match(value):
            return date(int(match[3]), MONTHS[match[2][:3].lower()], int(match[1]))
        return parsedate_to_datetime(value).date()
    except (ValueError, TypeError, IndexError, OverflowError):
        return None


def _drop_blocks(text: str, open_re, close_re) -> str:
    """Remove script or style elements in one forward pass."""
    kept, position = [], 0
    while opening := open_re.search(text, position):
        kept.append(text[position : opening.start()])
        closing = close_re.search(text, opening.end())
        if not closing:
            return "".join(kept)
        position = closing.end()
    kept.append(text[position:])
    return "".join(kept)


def _attributes(raw: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for name, double, single, bare in ATTRIBUTE_RE.findall(" ".join(raw[:MAX_TAG_LENGTH].split())):
        found.setdefault(name.lower(), _unescape(double or single or bare).strip())
    return found


def _unescape(value: str) -> str:
    return html.unescape(LONG_ENTITY_RE.sub(" ", value))


def _split_scripts(text: str) -> tuple[list, str]:
    """Return (parsed JSON-LD blocks, markup without scripts and comments) in one pass."""
    blocks, kept, position = [], [], 0
    while opening := COMMENT_OR_SCRIPT_RE.search(text, position):
        kept.append(text[position : opening.start()])
        if opening[0] == "<!--":
            end = text.find("-->", opening.end())
            if end == -1:
                return blocks, "".join(kept)
            position = end + 3
            continue
        closing = SCRIPT_CLOSE_RE.search(text, opening.end())
        if not closing:
            return blocks, "".join(kept)
        position = closing.end()
        raw = text[opening.end() : closing.start()]
        if "ld+json" in opening[1].lower() and len(raw) <= MAX_JSON_LD_LENGTH and len(blocks) < MAX_JSON_LD_BLOCKS:
            try:
                blocks.append(json.loads(raw, strict=False))
            except (ValueError, RecursionError):
                continue
    kept.append(text[position:])
    return blocks, "".join(kept)


def _json_ld_nodes(blocks: list) -> list[dict]:
    """Nodes that describe this page: top level, @graph members and their main entity.

    Dates nested elsewhere usually belong to comments, reviews or related articles.
    """
    nodes: list[dict] = []
    pending = deque(blocks)
    for _ in range(MAX_JSON_LD_STEPS):
        if not pending or len(nodes) >= MAX_JSON_LD_NODES:
            break
        item = pending.popleft()
        if isinstance(item, list):
            pending.extend(item[:MAX_JSON_LD_NODES])
        elif isinstance(item, dict):
            nodes.append(item)
            pending.extend(item[key] for key in ("@graph", "mainEntity", "mainEntityOfPage") if key in item)
    return nodes


def _json_ld_type(node: dict) -> str:
    kind = node.get("@type")
    kind = kind[0] if isinstance(kind, list) and kind else kind
    return kind if isinstance(kind, str) and TYPE_RE.match(kind) else ""


def _names_page(node: dict, page_url: str) -> bool | None:
    """True when the item names the checked page, False when it names another, None when silent."""
    main = node.get("mainEntityOfPage")
    main = main.get("@id") if isinstance(main, dict) else main
    stated = [name for name in (node.get("url"), main) if isinstance(name, str) and name.strip()]
    if not page_url:
        return None
    # Compare without the query, which tracking parameters often change.
    wanted = _page_key(page_url)[:2]
    if any(_joined_key(page_url, name) == wanted for name in stated):
        return True
    if stated:
        return False
    identifier = node.get("@id")
    return True if isinstance(identifier, str) and _joined_key(page_url, identifier) == wanted else None


def _joined_key(page_url: str, name: str) -> tuple[str, str]:
    try:
        return _page_key(urljoin(page_url, name.strip()))[:2]
    except ValueError:
        return "", name


def _own_rows(rows: list[tuple[str, bool | None, DateSignal]]) -> list[DateSignal]:
    """Keep items about this page; unnamed items of one type with different dates are usually a list."""
    days: dict[str, set] = {}
    for kind, names_page, row in rows:
        if names_page is None and row.day >= EARLIEST_DAY:
            days.setdefault(kind, set()).add(row.day)
    return [row for kind, names, row in rows if names or (names is None and len(days.get(kind, ())) <= 1)]


def page_signals(text: str, page_url: str = "") -> list[DateSignal]:
    """Dates stated in the page's own markup, most direct first."""
    blocks, text = _split_scripts(text)
    updated: list[DateSignal] = []
    published: list[DateSignal] = []

    def add(rows: list[DateSignal], kind: str, source: str, value) -> None:
        if not isinstance(value, str) or not value.strip():
            return
        day = parse_date(value)
        if day is None:
            return
        stated = " ".join(value.split())[:60].encode("utf-8", "replace").decode()
        rows.append(DateSignal(source=source, kind=kind, stated=stated, day=day))

    nodes: dict[str, list] = {"dateModified": [], "datePublished": []}
    for node in _json_ld_nodes(blocks):
        kind = _json_ld_type(node)
        if kind in {"Comment", "Review", "WebSite"}:
            continue
        suffix = f" ({kind})" if kind else ""
        for name, collected in nodes.items():
            rows: list[DateSignal] = []
            add(rows, "updated" if name == "dateModified" else "published", f"Structured data {name}{suffix}", node.get(name))
            collected.extend((kind, _names_page(node, page_url), row) for row in rows)
    updated.extend(_own_rows(nodes["dateModified"]))
    published.extend(_own_rows(nodes["datePublished"]))

    text = _drop_blocks(text, STYLE_OPEN_RE, STYLE_CLOSE_RE)
    microdata: dict[str, list[DateSignal]] = {"datemodified": [], "datepublished": []}
    for match in islice(DATE_TAG_RE.finditer(text), MAX_DATE_TAGS):
        tag, raw = match.groups()
        attributes = _attributes(raw)
        value = attributes.get("content") or attributes.get("datetime") or ""
        if tag.lower() == "meta":
            name = (attributes.get("property") or attributes.get("name") or attributes.get("http-equiv") or "").lower()
            if name in META_UPDATED:
                add(updated, "updated", f"Meta tag {name}", value)
            elif name in META_PUBLISHED:
                add(published, "published", f"Meta tag {name}", value)
        prop = attributes.get("itemprop", "").lower()
        if prop in microdata:
            kind = "updated" if prop == "datemodified" else "published"
            label = "dateModified" if kind == "updated" else "datePublished"
            add(microdata[prop], kind, f"Microdata {label}", value)

    # Keep block boundaries, so "Updated" must open a line rather than sit inside a sentence.
    visible = _unescape(ANY_TAG_RE.sub("\x00", INLINE_TAG_RE.sub(" ", text)))
    rows = [row for line in visible.split("\x00") if (row := " ".join(line.split()))]
    # A label and its date often sit in neighbouring cells or on either side of a line break.
    lines = "".join(row + (" " if VISIBLE_LABEL_RE.match(row) else "\n") for row in rows)
    phrases: list[DateSignal] = []
    for match in VISIBLE_RE.finditer(lines):
        add(phrases, "updated", "Visible text on the page", match[1])

    # Several different dates of one kind usually mean a list of other pages or comments.
    for rows, target in (
        (microdata["datemodified"], updated),
        (microdata["datepublished"], published),
        (phrases, updated),
    ):
        if len({row.day for row in rows}) == 1:
            target.append(rows[0])
    return _limit(updated) + _limit(published)


def _limit(rows: list[DateSignal]) -> list[DateSignal]:
    kept: list[DateSignal] = []
    for row in rows:
        same_source = [item for item in kept if item.source == row.source]
        if any(item.day == row.day for item in same_source) or len(same_source) >= MAX_ROWS_PER_SOURCE:
            continue
        kept.append(row)
    return kept


def _decode(body: bytes, headers: dict[str, str]) -> tuple[str | None, bool]:
    """Return (text, truncated); text is None when the body cannot be read."""
    truncated = len(body) >= PAGE_MAX_BYTES
    encoding = headers.get("Content-Encoding", "").strip().lower()
    if encoding in {"gzip", "x-gzip"}:
        unpacker = zlib.decompressobj(31)
        try:
            body = unpacker.decompress(body, PAGE_MAX_BYTES)
        except zlib.error:
            return None, truncated
        truncated = truncated or not unpacker.eof
    elif encoding not in {"", "identity"}:
        return None, truncated
    match = re.search(r"charset=[\"']?([\w-]{1,40})", headers.get("Content-Type", ""), re.IGNORECASE)
    charset = match[1] if match and CHARSET_RE.match(match[1]) else "utf-8"
    try:
        return body.decode(charset, errors="replace"), truncated
    except (LookupError, UnicodeError):
        return body.decode("utf-8", errors="replace"), truncated


def _bare_host(host: str) -> str:
    return host[4:] if host.startswith("www.") else host


def _page_key(url: str) -> tuple[str, str, str]:
    try:
        parts = urlsplit(url)
    except ValueError:
        return "", url, ""
    return _bare_host((parts.hostname or "").rstrip(".").lower()), unquote(parts.path).rstrip("/"), parts.query


def _redirect_target(url: str, location: str) -> tuple[str, str] | None:
    """Follow only within the same domain, treating the www name as the same site."""
    try:
        parts = urlsplit(urljoin(url, location))
        host = (parts.hostname or "").rstrip(".").lower()
        if parts.port not in {None, 443 if parts.scheme == "https" else 80}:
            return None
        if parts.scheme not in {"http", "https"} or parts.username or parts.password:
            return None
        if _bare_host(host) != _bare_host(urlsplit(url).hostname or "") or len(location) > MAX_INPUT_LENGTH:
            return None
        if any(ord(char) < 33 for char in location):
            return None
        return normalize_host(host), _request_path(parts)
    except (ValueError, FinderInputError):
        return None


def check_page_dates(
    raw_input: str, *, resolver=None, page_fetcher=None, fetcher=None, clock=time.monotonic, now=None
) -> PageDatesResult:
    page_fetcher = page_fetcher or fetch_with_headers
    fetcher = fetcher or fetch
    now = now or datetime.now(timezone.utc)
    host, path = normalize_page_url(raw_input)
    started = clock()
    deadline = started + TOTAL_BUDGET_SECONDS
    if resolver is None:

        def resolver(name):
            return resolve_public_address(name, deadline=deadline, clock=clock)

    addresses = {host: resolver(host)}
    first_url = f"https://{host}{path}"
    result = PageDatesResult(url=first_url, host=host, today=now.date())
    visited: set[str] = set()
    headers: dict[str, str] = {}
    body = b""
    status = 0
    while True:
        visited.add(result.url)
        try:
            status, headers, body = page_fetcher(
                result.host, addresses[result.host], path, PAGE_MAX_BYTES, started + PAGE_BUDGET_SECONDS,
                accept=PAGE_ACCEPT,
            )
        except Exception:  # noqa: BLE001 - every network failure is reported the same way
            headers, status = {}, 0
            result.page_outcome, result.page_detail = "error", "no complete response"
            break
        if status in REDIRECT_STATUSES:
            location = headers.get("Location", "").strip()
            target = _redirect_target(result.url, location)
            next_url = f"https://{target[0]}{target[1]}" if target else ""
            if not target or next_url in visited or len(visited) > MAX_REDIRECTS:
                result.page_outcome, result.page_detail = "redirect", _clean_location(location)
                return result
            next_host, path = target
            if next_host not in addresses:
                addresses[next_host] = resolver(next_host)
            result.host, result.url, result.redirected_from = next_host, next_url, first_url
            continue
        if status in {404, 410}:
            result.page_outcome = "missing"
            return result
        if status != 200:
            result.page_outcome, result.page_detail = "error", f"HTTP {status}"
            break
        content_type = headers.get("Content-Type", "").lower()
        result.page_outcome = "read" if not content_type or "html" in content_type else "not_html"
        break

    found: list[DateSignal] = []
    if result.page_outcome == "read":
        text, result.page_truncated = _decode(body, headers)
        try:
            found = page_signals(text, result.url) if text is not None else []
        except Exception:  # noqa: BLE001 - odd markup must not break the tool
            text = None
        if text is None:
            result.page_outcome, result.page_detail = "error", "the response could not be decoded"
    updated = [item for item in found if item.kind == "updated"]
    published = [item for item in found if item.kind == "published"]
    stated = _sitemap_signal(result, addresses[result.host], fetcher, clock, deadline)
    if stated:
        updated.append(stated)
    if headers.get("Last-Modified") and status == 200:
        header = _header_signal(headers.get("Last-Modified", ""), now)
        if header:
            updated.append(header)
    result.signals = updated + published
    for item in result.signals:
        # Allow one day for sites ahead of UTC.
        if item.day and item.day > result.today + timedelta(days=1):
            item.caution = "This date is in the future, so it is not used."
        elif item.day and item.day < EARLIEST_DAY:
            item.caution = "This looks like a placeholder, not a real date."
    return result


def _header_signal(value: str, now: datetime) -> DateSignal | None:
    value = value.strip()[:60]
    try:
        moment = parsedate_to_datetime(value)
    except (ValueError, TypeError, IndexError, OverflowError):
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    signal = DateSignal(source=HEADER_SOURCE, kind="updated", stated=value, day=moment.date())
    if abs(now - moment) <= HEADER_AT_REQUEST:
        signal.caution = "The server set this within minutes of our check, so it reflects the request, not an edit."
    return signal


def _sitemap_signal(result: PageDatesResult, address: str, fetcher, clock, deadline) -> DateSignal | None:
    """Look the page up in the site's first readable sitemap on the same host."""
    host = result.host
    candidates: list[str] = []
    try:
        status, _, body = fetcher(host, address, "/robots.txt", ROBOTS_MAX_BYTES, deadline)
        if status == 200:
            candidates = [
                url
                for url in parse_robots(body)[0]
                if (path := _same_host_path(url, host)) and path != "/" and not urlsplit(url).path.lower().endswith(".gz")
            ][:1]
    except Exception:  # noqa: BLE001 - robots.txt is optional here
        pass
    result.sitemap_url = candidates[0] if candidates else f"https://{host}/sitemap.xml"
    result.sitemap_outcome = "unreadable"
    if clock() >= deadline:
        return None
    key = _page_key(result.url)
    try:
        inventory = build_inventory(
            result.sitemap_url,
            resolver=lambda name: address,
            fetcher=fetcher,
            clock=clock,
            today=result.today,
            deadline=deadline,
            stop_when=lambda url: _page_key(url) == key,
        )
    except FinderInputError:
        return None
    if not inventory.entries:
        return None
    entry = next((item for item in inventory.entries if _page_key(item.url) == key), None)
    if entry is None:
        result.sitemap_outcome = "not_listed" if inventory.complete else "not_listed_partial"
        return None
    if entry.lastmod_date is None:
        result.sitemap_outcome = "listed_undated"
        return None
    result.sitemap_outcome = "listed"
    signal = DateSignal(source="Sitemap lastmod", kind="updated", stated=entry.lastmod[:40], day=entry.lastmod_date)
    dated = [item for item in inventory.entries if item.lastmod_date]
    same = sum(item.lastmod_date == entry.lastmod_date for item in dated)
    if len(dated) >= SHARED_DATE_MIN_PAGES and same / len(dated) >= SHARED_DATE_RATIO:
        signal.caution = (
            f"{same} of {len(dated)} dated pages in this sitemap share this day, "
            "which usually means a rebuild or import, not an edit to this page."
        )
    return signal


def page_dates_outcome(result) -> str:
    """Fixed outcome class for anonymous analytics; never the address or its dates."""
    if not isinstance(result, PageDatesResult):
        return "incomplete"
    if result.best:
        return "found"
    if result.page_outcome in {"read", "not_html", "missing"} and not result.page_truncated:
        return "not_found"
    return "incomplete"
