"""Bounded search for words or phrases across the pages of one public website.

Finds the site's sitemap, opens a limited number of its pages over HTTPS and
reports which ones contain any of the entered phrases. It uses the sitemap
finder's pinned-address fetch, follows robots.txt, opens only a few pages at a
time and stops when the site pushes back. The entered address, the phrases and
the matches are never logged, stored or sent to analytics.

Markup is reduced to text with the linear patterns of ``core.page_dates``, so a
hostile page cannot make the search slow.
"""

import csv
import io
import re
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from urllib.parse import unquote, urlsplit

from core.page_dates import (
    ANY_TAG_RE,
    INLINE_TAG_RE,
    PAGE_ACCEPT,
    PAGE_MAX_BYTES,
    REDIRECT_STATUSES,
    STYLE_CLOSE_RE,
    STYLE_OPEN_RE,
    _attributes,
    _bare_host,
    _decode,
    _drop_blocks,
    _redirect_target,
    _split_scripts,
    _unescape,
    normalize_page_url,
)
from core.sitemap_finder import (
    ROBOTS_MAX_BYTES,
    FinderInputError,
    fetch_with_headers,
    find_sitemaps,
    normalize_host,
    resolve_public_address,
)
from core.sitemap_inventory import _csv_safe, build_inventory, normalize_sitemap_url

MAX_INPUT_LENGTH = 2100
MAX_PHRASES = 10
MIN_PHRASE_LENGTH = 2
MAX_PHRASE_LENGTH = 100
MAX_PHRASE_INPUT = 1200
PAGES_PER_RUN = 50
CONCURRENCY = 4
SITEMAP_BUDGET_SECONDS = 10
TOTAL_BUDGET_SECONDS = 28
PAGE_BUDGET_SECONDS = 8
MAX_REDIRECTS = 2
# With this many failures and no page read, the site is refusing us: stop asking.
GIVE_UP_AFTER = 8
CONTEXT_CHARS = 60
MIN_TEXT_CHARS = 200
# A phrase on this share of the pages is usually in a shared header or footer.
SHARED_MIN_PAGES = 5
SHARED_RATIO = 0.8
ROBOTS_AGENT = "staleawaysitemapfinder"
MAX_ROBOTS_RULES = 500

TITLE_RE = re.compile(r"<title\b[^<>]*>([^<]*)", re.IGNORECASE)
META_RE = re.compile(r"<meta\b([^<>]*)>", re.IGNORECASE)
# Menus often put links side by side with no space, but they are read as separate words.
ADJACENT_LINKS_RE = re.compile(r"</a\s*>(?=<a\b)", re.IGNORECASE)
HEAD_CLOSE_RE = re.compile(r"</head\s*>|<body\b", re.IGNORECASE)
_TRANSLATE = str.maketrans(
    {
        "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
        "\u2010": "-", "\u2011": "-", "\u2013": "-", "\u2014": "-", "\u2212": "-",
        "\u200b": None, "\u00ad": None,
    }
)  # fmt: skip


@dataclass
class Match:
    url: str
    phrase: str
    count: int
    place: str  # "Page text", "Page title" or "Search description"
    before: str
    found: str
    after: str


@dataclass
class PhraseSummary:
    phrase: str
    pages: int
    count: int
    shared: bool


@dataclass
class SearchResult:
    host: str
    sitemap_url: str
    phrases: list[str]
    whole_words: bool
    start: int
    total: int
    sitemap_complete: bool = True
    read: int = 0
    refused_by_robots: int = 0
    failed: list[tuple[str, str]] = field(default_factory=list)
    not_html: int = 0
    little_text: int = 0
    truncated: int = 0
    not_opened: int = 0
    other_host: int = 0
    stopped: str = ""  # "", "time" or "refused"
    matches: list[Match] = field(default_factory=list)

    @property
    def next_start(self) -> int | None:
        """Where the next run continues, or None when there is nothing left or no point."""
        reached = self.start + self.attempted
        if self.stopped == "refused" or not self.attempted or reached >= self.total:
            return None
        return reached

    @property
    def attempted(self) -> int:
        return self.read + self.refused_by_robots + len(self.failed) + self.not_html

    @property
    def first_position(self) -> int:
        return self.start + 1

    @property
    def last_position(self) -> int:
        return self.start + self.attempted

    @property
    def remaining(self) -> int:
        return max(0, self.total - self.last_position)

    @property
    def pages_with_matches(self) -> int:
        return len({match.url for match in self.matches})

    @property
    def summaries(self) -> list[PhraseSummary]:
        rows = []
        for phrase in self.phrases:
            found = [match for match in self.matches if match.phrase == phrase]
            in_text = sum(match.place == "Page text" for match in found)
            shared = self.read >= SHARED_MIN_PAGES and in_text / self.read >= SHARED_RATIO
            rows.append(
                PhraseSummary(phrase, len({m.url for m in found}), sum(m.count for m in found), shared)
            )
        return rows

    @property
    def complete(self) -> bool:
        """Every page the sitemap lists was read in full during this run."""
        return (
            self.sitemap_complete
            and self.start == 0
            and self.read == self.total
            and not (self.truncated or self.little_text or self.other_host)
        )

    def to_csv(self) -> str:
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(["url", "phrase", "times", "where", "context", "action", "notes"])
        for match in self.matches:
            context = f"{match.before}{match.found}{match.after}"
            writer.writerow(
                [_csv_safe(match.url), _csv_safe(match.phrase), match.count, match.place, _csv_safe(context), "", ""]
            )
        return buffer.getvalue()


def _plain(text: str) -> str:
    """Even out typographic variants and spacing without changing the words."""
    return " ".join(unicodedata.normalize("NFKC", text or "").translate(_TRANSLATE).split())


def parse_phrases(raw: str) -> list[str]:
    phrases: list[str] = []
    seen: set[str] = set()
    for line in (raw or "").splitlines():
        phrase = _plain(line)
        if not phrase or phrase.casefold() in seen:
            continue
        if len(phrase) < MIN_PHRASE_LENGTH:
            raise FinderInputError("Each word or phrase needs at least two characters.")
        if len(phrase) > MAX_PHRASE_LENGTH:
            raise FinderInputError(f"Keep each word or phrase under {MAX_PHRASE_LENGTH} characters.")
        seen.add(phrase.casefold())
        phrases.append(phrase)
    if not phrases:
        raise FinderInputError("Enter at least one word or phrase to look for.")
    if len(phrases) > MAX_PHRASES:
        raise FinderInputError(f"Enter up to {MAX_PHRASES} words or phrases, one per line.")
    return phrases


def _needs_boundary(char: str) -> bool:
    # Thai, Chinese, Japanese and similar scripts do not put spaces between words.
    return char.isalnum() and ord(char) < 0x0E00


def phrase_pattern(phrase: str, whole_words: bool) -> re.Pattern:
    pattern = re.escape(phrase)
    if whole_words:
        if _needs_boundary(phrase[0]):
            pattern = r"(?<!\w)" + pattern
        if _needs_boundary(phrase[-1]):
            pattern += r"(?!\w)"
    return re.compile(pattern, re.IGNORECASE)


def page_texts(markup: str) -> list[tuple[str, str]]:
    """Return (place, text) for what a page says: its title, search description and visible text."""
    _, markup = _split_scripts(markup)
    markup = _drop_blocks(markup, STYLE_OPEN_RE, STYLE_CLOSE_RE)
    head_end = HEAD_CLOSE_RE.search(markup)
    head, body = (markup[: head_end.start()], markup[head_end.start() :]) if head_end else (markup, markup)
    title = TITLE_RE.search(head)
    description = ""
    for match in META_RE.finditer(head):
        attributes = _attributes(match[1])
        if attributes.get("name", "").lower() == "description":
            description = attributes.get("content", "")
            break
    if not head_end and title:
        body = body[: title.start()] + body[title.end() :]
    # Block tags separate sentences; inline tags such as <b> can sit inside a phrase.
    visible = _unescape(ANY_TAG_RE.sub("\x00", INLINE_TAG_RE.sub("", ADJACENT_LINKS_RE.sub("\x00", body))))
    lines = [line for part in visible.split("\x00") if (line := _plain(part))]
    return [
        ("Page title", _plain(_unescape(title[1])) if title else ""),
        ("Search description", _plain(description)),
        ("Page text", "\n".join(lines)),
    ]


def find_matches(url: str, texts: list[tuple[str, str]], patterns: list[tuple[str, re.Pattern]]) -> list[Match]:
    rows = []
    for phrase, pattern in patterns:
        for place, text in texts:
            first, count = None, 0
            for hit in pattern.finditer(text):
                first = first or hit
                count += 1
            if not first:
                continue
            before = text[max(0, first.start() - CONTEXT_CHARS) : first.start()].replace("\n", " ")
            after = text[first.end() : first.end() + CONTEXT_CHARS].replace("\n", " ")
            rows.append(
                Match(
                    url=url,
                    phrase=phrase,
                    count=count,
                    place=place,
                    before=("…" if first.start() > CONTEXT_CHARS else "") + before,
                    found=first[0],
                    after=after + ("…" if first.end() + CONTEXT_CHARS < len(text) else ""),
                )
            )
    return rows


# --- robots.txt ---------------------------------------------------------------------------


def parse_robots_rules(text: str) -> list[tuple[bool, str]]:
    """Return (allowed, path pattern) rules of the group that applies to this tool."""
    groups: dict[str, list[tuple[bool, str]]] = {}
    agents: list[str] = []
    in_rules = False
    count = 0
    for line in text.splitlines():
        name, _, value = line.split("#", 1)[0].partition(":")
        name, value = name.strip().lower(), value.strip()
        if name == "user-agent":
            if in_rules:
                agents, in_rules = [], False
            agents.append(value.lower())
            groups.setdefault(value.lower(), [])
        elif name in {"allow", "disallow"}:
            in_rules = True
            if value and count < MAX_ROBOTS_RULES:
                count += 1
                for agent in agents:
                    groups[agent].append((name == "allow", value))
    return groups.get(ROBOTS_AGENT, groups.get("*", []))


def _rule_matches(pattern: str, path: str) -> bool:
    """Match a robots.txt path with ``*`` and ``$`` without regular-expression backtracking."""
    anchored = pattern.endswith("$")
    parts = (pattern[:-1] if anchored else pattern).split("*")
    if not path.startswith(parts[0]):
        return False
    position = len(parts[0])
    for part in parts[1:-1]:
        found = path.find(part, position)
        if found == -1:
            return False
        position = found + len(part)
    if len(parts) == 1:
        return not anchored or position == len(path)
    if anchored:
        return path.endswith(parts[-1]) and len(path) - len(parts[-1]) >= position
    return path.find(parts[-1], position) != -1


def robots_allows(rules: list[tuple[bool, str]], path: str) -> bool:
    """The longest matching rule wins, and an equally long Allow beats a Disallow (RFC 9309)."""
    path = unquote(path)
    best = (-1, True)
    for allowed, pattern in rules:
        pattern = unquote(pattern)
        if _rule_matches(pattern, path):
            best = max(best, (len(pattern), allowed))
    return best[1]


# --- the search ---------------------------------------------------------------------------


@dataclass
class _Reading:
    outcome: str  # read, robots, failed, not_html or not_opened
    detail: str = ""
    matches: list[Match] = field(default_factory=list)
    little_text: bool = False
    truncated: bool = False


def _origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def _find_sitemap(raw: str, finder) -> str:
    """Accept a website or a sitemap address and return the sitemap to read."""
    value = (raw or "").strip()
    if len(value) > MAX_INPUT_LENGTH:
        raise FinderInputError("That website address is too long.")
    host = normalize_host(value)
    try:
        path = urlsplit(value if "://" in value else "https://" + value).path
    except ValueError as error:
        raise FinderInputError("Enter a valid website address, such as example.com.") from error
    if "sitemap" in path.lower() or path.lower().endswith(".xml"):
        return normalize_sitemap_url(value)[0]
    found = finder(host)
    # A site can name a sitemap on somebody else's domain. Only search the site that was entered.
    site = _bare_host(host)
    usable = [
        item for item in found.candidates if item.listable and _bare_host(normalize_host(_origin(item.url))) == site
    ]
    confirmed = [item for item in usable if item.outcome in {"urlset", "index"}]
    for item in confirmed or usable:
        return item.url
    raise FinderInputError(
        "No sitemap was found for that website, so there is no page list to search. "
        "If you know the sitemap address, enter it instead."
    )


def search_site(
    raw_site: str,
    raw_phrases: str,
    *,
    whole_words: bool = True,
    start: int = 0,
    allow_host=None,
    finder=None,
    resolver=None,
    fetcher=None,
    page_fetcher=None,
    clock=time.monotonic,
) -> SearchResult:
    """Search up to ``PAGES_PER_RUN`` sitemap pages, beginning at position ``start``.

    ``allow_host`` is asked once, before any page is opened, whether this website may be
    searched again so soon.
    """
    phrases = parse_phrases(raw_phrases)
    patterns = [(phrase, phrase_pattern(phrase, whole_words)) for phrase in phrases]
    page_fetcher = page_fetcher or fetch_with_headers
    began = clock()
    deadline = began + TOTAL_BUDGET_SECONDS
    if resolver is None:

        def resolver(name):
            return resolve_public_address(name, deadline=deadline, clock=clock)

    sitemap_url = _find_sitemap(raw_site, finder or find_sitemaps)
    if allow_host and not allow_host(_bare_host(urlsplit(sitemap_url).hostname or "")):
        raise FinderInputError(
            "This website was searched several times in the last few minutes. Wait ten minutes and try again."
        )
    inventory = build_inventory(
        sitemap_url,
        resolver=resolver,
        fetcher=fetcher,
        clock=clock,
        deadline=min(deadline, clock() + SITEMAP_BUDGET_SECONDS),
    )
    if not inventory.entries:
        raise FinderInputError(
            "The sitemap could not be read, so there is no page list to search. "
            "Open it in your browser to check it, or enter a different sitemap address."
        )
    site = _bare_host(inventory.host)
    urls: list[str] = []
    other_host = 0
    for entry in inventory.entries:
        try:
            host, path = normalize_page_url(entry.url)
        except FinderInputError:
            other_host += 1
            continue
        if _bare_host(host) != site:
            other_host += 1
            continue
        urls.append(f"https://{host}{path}")
    urls = list(dict.fromkeys(urls))
    start = start if 0 <= start < len(urls) else 0
    result = SearchResult(
        host=inventory.host,
        sitemap_url=sitemap_url,
        phrases=phrases,
        whole_words=whole_words,
        start=start,
        total=len(urls),
        sitemap_complete=inventory.complete,
        other_host=other_host,
    )
    batch = urls[start : start + PAGES_PER_RUN]
    if not batch:
        raise FinderInputError("The sitemap lists no pages on this website, so there is nothing to search.")

    hosts = _Hosts(resolver, page_fetcher, deadline)
    state = _State()

    def read(url: str) -> _Reading:
        if state.refused.is_set() or clock() >= deadline - 1:
            return _Reading("not_opened")
        reading = _read_page(url, hosts, page_fetcher, min(deadline, clock() + PAGE_BUDGET_SECONDS), patterns)
        state.record(reading)
        return reading

    with ThreadPoolExecutor(max_workers=CONCURRENCY) as pool:
        readings = list(pool.map(read, batch))

    # Pages are started in order, so the ones not opened are at the end of the batch.
    for url, reading in zip(batch, readings, strict=True):
        if reading.outcome == "not_opened":
            result.not_opened += 1
        elif reading.outcome == "robots":
            result.refused_by_robots += 1
        elif reading.outcome == "not_html":
            result.not_html += 1
        elif reading.outcome == "failed":
            result.failed.append((url, reading.detail))
        else:
            result.read += 1
            result.little_text += reading.little_text
            result.truncated += reading.truncated
            result.matches.extend(reading.matches)
    if state.refused.is_set():
        result.stopped = "refused"
    elif result.not_opened:
        result.stopped = "time"
    return result


class _State:
    """Notice when a site is refusing requests, so the search stops instead of insisting."""

    def __init__(self):
        self.refused = threading.Event()
        self._lock = threading.Lock()
        self._failed = 0
        self._read = 0

    def record(self, reading: _Reading) -> None:
        with self._lock:
            if reading.outcome == "failed":
                self._failed += 1
            elif reading.outcome in {"read", "not_html"}:
                self._read += 1
            if reading.detail == "HTTP 429" or (self._failed >= GIVE_UP_AFTER and not self._read):
                self.refused.set()


class _Hosts:
    """Resolve each host once and read its robots.txt once, for the site's www and bare names."""

    def __init__(self, resolver, page_fetcher, deadline):
        self._resolver, self._fetcher, self._deadline = resolver, page_fetcher, deadline
        self._lock = threading.Lock()
        self._known: dict[str, tuple[str, list[tuple[bool, str]] | None]] = {}

    def get(self, host: str) -> tuple[str, list[tuple[bool, str]] | None]:
        """Return (address, rules). Rules are None when robots.txt could not be read."""
        with self._lock:
            if host not in self._known:
                address = self._resolver(host)
                self._known[host] = (address, self._rules(host, address))
            return self._known[host]

    def _rules(self, host: str, address: str) -> list[tuple[bool, str]] | None:
        # RFC 9309: a missing file allows everything, a server failure allows nothing.
        try:
            status, headers, body = self._fetcher(host, address, "/robots.txt", ROBOTS_MAX_BYTES, self._deadline)
        except Exception:  # noqa: BLE001 - every network failure is the same outcome
            return None
        if status == 200:
            text, _ = _decode(body, headers)
            return parse_robots_rules(text or "")
        return None if status >= 500 or status == 429 else []


def _read_page(url: str, hosts: _Hosts, page_fetcher, deadline: float, patterns) -> _Reading:
    current = url
    visited: set[str] = set()
    try:
        while True:
            visited.add(current)
            parts = urlsplit(current)
            path = parts.path + (f"?{parts.query}" if parts.query else "")
            address, rules = hosts.get(parts.hostname or "")
            if rules is None:
                return _Reading("failed", "robots.txt could not be read")
            if not robots_allows(rules, path):
                return _Reading("robots")
            status, headers, body = page_fetcher(
                parts.hostname, address, path, PAGE_MAX_BYTES, deadline, accept=PAGE_ACCEPT
            )
            if status not in REDIRECT_STATUSES:
                break
            target = _redirect_target(current, headers.get("Location", "").strip())
            following = f"https://{target[0]}{target[1]}" if target else ""
            if not target or following in visited or len(visited) > MAX_REDIRECTS:
                return _Reading("failed", "redirects elsewhere")
            current = following
        if status != 200:
            return _Reading("failed", f"HTTP {status}")
        content_type = headers.get("Content-Type", "").lower()
        if content_type and "html" not in content_type:
            return _Reading("not_html")
        text, truncated = _decode(body, headers)
        if text is None:
            return _Reading("failed", "the response could not be decoded")
        texts = page_texts(text)
        return _Reading(
            "read",
            matches=find_matches(url, texts, patterns),
            little_text=len(texts[-1][1]) < MIN_TEXT_CHARS,
            truncated=truncated,
        )
    except Exception:  # noqa: BLE001 - one odd page must not end the search
        return _Reading("failed", "no complete response")


def text_search_outcome(result) -> str:
    """Fixed outcome class for anonymous analytics; never the site, the phrases or counts."""
    if not isinstance(result, SearchResult) or not result.read:
        return "incomplete"
    if result.matches:
        return "found"
    return "not_found" if result.complete else "incomplete"
