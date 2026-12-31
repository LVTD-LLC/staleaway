No single method finds every PDF on a website. Use three together: search Google for `site:example.org filetype:pdf`, open the file library in your website editor, and crawl the site to see which pages link to each file. Google shows what strangers can find. The library shows what you uploaded. The crawl shows what visitors can click.

Do not rely on your sitemap for this. We checked 246 websites on .org, .edu, .gov and similar addresses that link to their own PDFs. Only 16 of them (7%) listed even one PDF in their sitemap.

<nav aria-label="On this page">
<p><strong>On this page</strong></p>
<ul>
<li><a href="#which">Which method finds which PDFs</a></li>
<li><a href="#google">Search Google for PDFs on one website</a></li>
<li><a href="#library">Check your website's file library</a></li>
<li><a href="#crawl">Crawl the site and list every PDF</a></li>
<li><a href="#one-page">List the PDFs on one page</a></li>
<li><a href="#sitemaps">What we found on 549 websites</a></li>
<li><a href="#next">What to do with the list</a></li>
<li><a href="#questions">Questions</a></li>
</ul>
</nav>

<h2 id="which">Which method finds which PDFs</h2>

| Method | Finds | Misses |
|---|---|---|
| Google search | PDFs that Google has in its index, linked or not | Files Google has not indexed. Google does not promise a full list |
| File library in your website editor | Every file uploaded there, including ones no page links to | Files added another way, such as by FTP or in a separate document system |
| Crawl | PDFs your pages link to, and where the links are | Files with no link, and links added by JavaScript in simple crawlers |
| Search Console | PDFs that appeared in Google's results in the dates you pick | PDFs nobody saw in search |

If you look after the site, start with the library, then crawl. If it is someone else's site, use Google.

<h2 id="google">Search Google for PDFs on one website</h2>

Type this into Google, with your own domain:

<pre><code>site:example.org filetype:pdf</code></pre>

Leave out `www`. Google's documentation says that [`site:example.com` also covers subdomains](https://developers.google.com/search/docs/monitor-debug/search-operators/all-search-site), which is useful because PDFs often sit on an address like `files.example.org`. Add a word or a year to narrow the list:

<pre><code>site:example.org filetype:pdf "price list"
site:example.org filetype:pdf 2022</code></pre>

The same page warns that the results do not always include every indexed address. An empty result does not prove that there are no PDFs.

If you can open the site's Search Console, you can also see which PDFs people come across. Open the Performance report, choose **Add filter**, then Pages, then [**URLs containing**](https://support.google.com/webmasters/answer/17011165), and enter `.pdf`. Export the list. These are good files to check first, because people see them before they see your website.

<h2 id="library">Check your website's file library</h2>

This is the only one of these methods that reliably shows PDFs no page links to any more. Those files still open for anyone who has the address, and Google may still show them.

### WordPress

Go to **Media → Library**, switch to the list view and choose **Documents** in the first filter. That shows PDFs together with Word files and similar documents. For PDFs only, open this address on your own site while you are logged in:

<pre><code>https://www.example.org/wp-admin/upload.php?mode=list&amp;attachment-filter=post_mime_type:application/pdf</code></pre>

We tested this on December 31, 2026 in a new WordPress 7.2 site with no plugins added. A small test script added and deleted the files with WordPress's own functions. Two things are easy to miss:

- **A new version does not replace the old one.** We added `price-list.pdf`, then added a newer file with the same name. WordPress saved the second one as `price-list-1.pdf`. We changed the link on the page, and the old price list still opened at its old address. A file added in a later month goes into a new folder, with the same result.
- **"Unattached" does not mean unused.** That filter lists files that were not uploaded to a page. Our old price list was not on it, although no page linked to it any more: WordPress remembers which page a file was uploaded to, not where it is linked.

To take a file offline, delete it from the library. In our test the old address then answered 404. WordPress's built-in sitemap did not list any of the PDFs.

### Squarespace and other website builders

Squarespace shows uploaded files [in the link editor](https://support.squarespace.com/hc/en-us/articles/205813928-Upload-rename-and-delete-files-on-your-site), where you can search, rename and delete them. A deleted file can still open from its direct link for a while: Squarespace says full removal takes [between eight and 38 days](https://support.squarespace.com/hc/en-us/articles/205812748-Image-and-file-URLs-in-Squarespace), and that you can ask for it sooner.

In other builders, look for a section called Files, Media or Documents.

<h2 id="crawl">Crawl the site and list every PDF</h2>

A crawler opens your pages one after another and notes every link. It is the way to learn **which page** links to an old PDF. Crawl only sites you look after or have permission to check, and keep it slow.

### Ready-made crawlers

- [SiteOne Crawler](https://github.com/janreges/siteone-crawler) is free and open source, for Windows, Mac and Linux. We tried the terminal version, 2.5.1. It saves a report you open in a browser, where PDFs have the type "Document". There is also a [desktop app](https://github.com/janreges/siteone-crawler-gui), which we did not test.
- [Integrity](https://peacockmedia.software/mac/integrity/) is a Mac app for checking links. The free version has no search or export. Integrity Plus has both and costs $20. We read its feature list and did not test it.

### A small script that makes a spreadsheet

If you have Python 3.9 or newer, this script needs nothing else. It reads the site's sitemap, follows links on the same website, and writes `pdfs.csv` with four columns: the PDF, the page it was first found on, whether it still opens, and the date of the file.

Open the box below, copy the script and save it as `find_pdfs.py`:

<details>
<summary>Show the script</summary>
<pre><code>import csv, gzip, http.client, sys, time
import urllib.error, urllib.request, urllib.robotparser
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from urllib.parse import quote, urldefrag, urljoin, urlsplit

START = sys.argv[1]
LIMIT = int(sys.argv[2]) if len(sys.argv) &gt; 2 else 500  # pages to open
AGENT = "find-pdfs/1.0"
LINKS = {"a": "href", "area": "href", "iframe": "src",
         "frame": "src", "embed": "src", "object": "data"}

class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self.base = [], ""
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "base":
            self.base = self.base or (attrs.get("href") or "").strip()
        elif attrs.get(LINKS.get(tag)):
            self.links.append(attrs[LINKS[tag]].strip())

def fetch(url, method="GET"):
    """Return status, type, file date, body, final address."""
    time.sleep(1)  # one request a second
    try:
        request = urllib.request.Request(
            url, headers={"User-Agent": AGENT}, method=method)
        with urllib.request.urlopen(request, timeout=30) as reply:
            kind = reply.headers.get_content_type()
            body = b""
            if method == "GET" and kind != "application/pdf":
                body = reply.read(50_000_000)
            if kind == "text/html":
                charset = reply.headers.get_content_charset() or "utf-8"
                body = body.decode(charset, "replace")
            date = reply.headers.get("Last-Modified", "")
            return reply.status, kind, date, body, reply.url
    except urllib.error.HTTPError as error:
        return error.code, "", "", b"", url
    except (OSError, ValueError, LookupError, http.client.HTTPException):
        return "no answer", "", "", b"", url

status, _, _, _, START = fetch(START)  # follows example.org to www
if status != 200:
    sys.exit(f"Could not open {START} ({status}). "
             "Check the address, including https://")
HOST = urlsplit(START).netloc
pdfs, queue, seen = {}, [START], {START: "start"}

def add(link, page, base=""):
    try:
        url = urldefrag(urljoin(base, link))[0]
        url = quote(url, safe="%/:=&amp;?~+!$,;'@()*[]")  # spaces, accents
        parts = urlsplit(url)
    except ValueError:
        return
    if parts.scheme not in ("http", "https"):
        return
    if parts.path.lower().endswith(".pdf"):
        pdfs.setdefault(url, page)
    elif parts.netloc == HOST and url not in seen:
        seen[url] = page
        queue.append(url)

robots = urllib.robotparser.RobotFileParser()
rules = fetch(urljoin(START, "/robots.txt"))[3]
if isinstance(rules, bytes):
    rules = rules.decode("utf-8-sig", "replace")
robots.parse(rules.splitlines())

sitemaps = robots.site_maps() or [urljoin(START, "/sitemap.xml")]
for sitemap in sitemaps:  # grows when a sitemap lists other sitemaps
    body = fetch(sitemap)[3]
    try:
        if body[:2] == b"\x1f\x8b":
            body = gzip.decompress(body)
        root = ET.fromstring(body)
    except (ET.ParseError, OSError, EOFError, ValueError):
        continue
    for entry in root:
        loc = next((part.text.strip() for part in entry
                    if part.tag.endswith("}loc") and part.text), "")
        if entry.tag.endswith("}sitemap") and loc not in sitemaps:
            sitemaps.append(loc)
        elif loc:
            add(loc, "sitemap")

opened = 0
while queue and opened &lt; LIMIT:
    url = queue.pop(0)
    if not robots.can_fetch(AGENT, url):
        continue
    opened += 1
    _, kind, _, body, final = fetch(url)
    if kind == "application/pdf":  # a PDF without .pdf in its address
        pdfs.setdefault(url, seen[url])
    elif kind == "text/html" and urlsplit(final).netloc == HOST:
        page = Page()
        page.feed(body)
        for link in page.links:
            add(link, url, urljoin(final, page.base))

with open("pdfs.csv", "w", newline="", encoding="utf-8-sig") as file:
    rows = csv.writer(file)
    rows.writerow(["pdf", "found on", "status", "file date"])
    for url, page in sorted(pdfs.items()):
        status, date = "not checked", ""
        if urlsplit(url).netloc != HOST or robots.can_fetch(AGENT, url):
            status, _, date, _, _ = fetch(url, "HEAD")
            if status != 200:  # some servers only answer a full request
                status, _, date, _, _ = fetch(url)
        rows.writerow([url, page, status, date])
print(f"Opened {opened} pages, {len(queue)} left. "
      f"Found {len(pdfs)} PDF addresses. See pdfs.csv.")</code></pre>
</details>

Then run it with your address. On Windows, type `py` instead of `python3`:

<pre><code>python3 find_pdfs.py https://www.example.org/</code></pre>

It sends about one request a second and opens up to 500 pages. Reading the sitemaps and checking each PDF come on top, so a large site can take an hour or more. The file is written at the end, so let it finish. For a bigger site, put a higher number after the address.

The script follows simple `robots.txt` rules, but not rules with a `*` inside the address. The list also includes PDFs on other websites that your pages link to. A 404 in the status column usually means a dead link. Open it in your browser before you change anything.

### What the two crawlers found in our test

We made a small test website with 12 PDFs, each placed in a different way, and one link to a PDF that no longer exists.

| Where the PDF was | Our script | SiteOne Crawler |
|---|---|---|
| Ordinary links, including capital letters, spaces and `?v=2` (5 PDFs) | Found | Found |
| Behind a download address without `.pdf` | Found | Found |
| Shown inside a page in a frame | Found | Missed |
| On another hostname | Found | Listed as skipped |
| On a page that only the sitemap lists | Found | Missed |
| Listed in the sitemap, not linked | Found | Missed |
| Link added by JavaScript | Missed | Missed |
| Not linked anywhere | Missed | Missed |
| Dead link | Reported as 404 | Reported as 404 |

We ran SiteOne from the home page with its normal settings, only slower. When we gave it the sitemap address instead, it did find the PDF listed there. The PDF that nothing links to is the reason to open the file library as well. No crawler can find it.

<h2 id="one-page">List the PDFs on one page</h2>

For a single long page, such as a page of board minutes, you do not need a crawler. Open the page in Chrome or Edge, press F12, choose **Console**, paste this line and press Enter:

<pre><code>[...new Set([...document.querySelectorAll("a[href]")].map(a =&gt; a.href).filter(h =&gt; /\.pdf($|[?#])/i.test(h)))].join("\n")</code></pre>

It prints each PDF address once. It also sees links that JavaScript added. The browser may ask you to type a short phrase before it lets you paste. That is a safety check: read any code before you paste it there, including ours.

<h2 id="sitemaps">What we found on 549 websites</h2>

On December 31, 2026 we opened the home page and up to 20 random pages on each of 549 websites on .org, .edu, .gov and similar addresses. Many belong to charities, schools and public bodies, but anyone can register a .org address. On 271 of them (49%), at least one of those pages linked to a PDF on the website's own domain.

| What we checked | Result |
|---|---|
| Sitemap lists at least one PDF | 16 of 246 websites (7%) |
| Sitemap lists at least one of the PDFs we had found | 13 of 246 websites |
| Some of the PDFs are on another hostname, such as files.example.org | 32 of 271 websites (12%) |
| At least one PDF we checked is gone (404 or 410) | 30 of 271 websites (11%) |
| At least one PDF we checked is more than five years old | 41 of 233 websites that gave a file date (18%) |

Leaving PDFs out of a sitemap is not a mistake. A sitemap is for the addresses you want in search results. But a review that starts from the sitemap never reaches the PDFs, and an old fee table inside one stays wrong.

**How we did it.** We drew 1,500 names at random from the .org, .edu, .gov and similar national addresses in the Tranco list of one million popular websites. We kept those with a sitemap we could read and at least ten ordinary pages in it, and that let us open at least ten pages. For the sitemap rows we used only the websites whose sitemap we could read to the end. The random pages came from up to three of each site's sitemap files. We checked up to ten PDFs on each site, and tried every failed one a second time. We counted only links with `.pdf` in the address and only about 21 pages a site, so the real number of sites with PDFs is higher. A file date is the date the server gives. It can change when a site moves, so a document can be older than its date.

<h2 id="next">What to do with the list</h2>

Do not start by reading every file. Sort the list first:

1. **Fix the dead links.** They already fail for visitors.
2. **Remove the old versions.** Look for names such as `price-list.pdf` next to `price-list-1.pdf`, or `form-2023` next to `form-2025`. Keep one.
3. **Check what people act on.** Prices, forms, opening hours, policies and safety information come before old newsletters.
4. **Give each file you keep an owner and a next check date.** The free [content audit template](/tools/content-audit-template) has columns for both. Paste the PDF addresses in as extra rows.
5. **Ask whether it should be a page.** A price list or an opening-hours sheet is easier to correct, and easier to read on a phone, as an ordinary web page.

When a PDF goes, decide what its old address should do, as you would for a page. [How to remove an old web page](/blog/remove-old-web-page) covers redirects, 404 and 410. If the file must stay online but out of Google, a normal "noindex" tag cannot go inside a PDF. Your server has to send [the `X-Robots-Tag` header](https://developers.google.com/search/docs/crawling-indexing/robots-meta-tag) with it. Do not block the file in `robots.txt` as well, because Google must open it to see the header.

### Keep PDFs in your review routine

The simplest habit is to open every linked PDF when you review the page that links to it. The [website content review checklist](/blog/website-content-review-checklist) has the other checks for that page, and the [content inventory tool](/tools/content-inventory) lists the pages in your sitemap.

Staleaway, our app, emails you a few pages from your sitemap on a schedule you choose. It has the same limit as any sitemap-based list: a PDF comes up only if your sitemap names it. It does not open or check files. It is paid after a 7-day free trial ([see pricing](/pricing)), and new accounts are by invitation. [Join the waitlist](/waitlist) if you would like the reminders.

<h2 id="questions">Questions</h2>

### How do I find hidden PDF files on a website?

If it is your website, open its file library or the uploads folder on the server. That is the most reliable way to find PDFs that no page links to. Check any separate document system as well. From outside, a Google search with site: and filetype:pdf can show some of them, because Google may still know a file after its link is gone.

### Does deleting a page also delete its PDFs?

Not in WordPress. In our test we deleted a page permanently, and its PDFs stayed in the Media Library and still opened at their own addresses. Delete them there as well. In other systems, open the PDF's address after you delete the page to see what happens.

### Should PDFs be in my sitemap?

Only the ones you want people to find in search results. Google can index PDFs, and a sitemap can list them. Leave out old versions and files that repeat a web page.
