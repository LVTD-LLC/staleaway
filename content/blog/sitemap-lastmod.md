In an XML sitemap, `lastmod` is the date a website says a page last changed. You can trust it on many sites, but check yours first. We read the sitemaps of 342 randomly chosen websites on December 22, 2026: 18% gave no dates at all, and among the 272 with enough dates to judge, 15% put the same day on nearly every page.

That matters if you plan to sort your pages by age and start with the oldest. When every page carries the date of the last site rebuild, "oldest first" is a list in no useful order. The check below takes about five minutes.

<nav aria-label="On this page">
<p><strong>On this page</strong></p>
<ul>
<li><a href="#what-lastmod-means">What lastmod means</a></li>
<li><a href="#what-we-found">What we found in 342 sitemaps</a></li>
<li><a href="#check-your-sitemap">Check your own sitemap</a></li>
<li><a href="#why-dates-go-wrong">Why the dates go wrong</a></li>
<li><a href="#google-and-bing">Do Google and Bing use lastmod?</a></li>
<li><a href="#content-reviews">Use the dates for content reviews</a></li>
<li><a href="#method">How we ran the study</a></li>
<li><a href="#questions">Questions</a></li>
</ul>
</nav>

<h2 id="what-lastmod-means">What lastmod means</h2>

`lastmod` is an optional field next to each page address in a sitemap:

<pre><code>&lt;url&gt;
  &lt;loc&gt;https://example.com/opening-hours&lt;/loc&gt;
  &lt;lastmod&gt;2026-11-03&lt;/lastmod&gt;
&lt;/url&gt;</code></pre>

The [Sitemaps protocol](https://www.sitemaps.org/protocol.html) says it must be the date the page was last modified, "not when the sitemap is generated". Google is stricter about what counts. It wants the date of the last [significant update](https://developers.google.com/search/docs/crawling-indexing/sitemaps/build-sitemap), such as a change to the main content, the structured data or the links. A new [copyright year in the footer](/blog/website-copyright-year) does not count.

### Which lastmod date formats are valid?

Use a plain date, or a date and time with a time zone. Google treats a time without a time zone as an invalid date.

| Value | Valid? | Why |
|---|---|---|
| `2026-11-03` | Yes | A date alone is enough |
| `2026-11-03T09:30:00+02:00` | Yes | Date, time and time zone offset |
| `2026-11-03T07:30:00Z` | Yes | `Z` means UTC |
| `2026-11-03T09:30:00` | No | The time has no time zone |
| `03/11/2026` | No | Not the required year-month-day format |

Bad formats turned out to be rare. Of the 272 websites with enough dates to judge, two had any value that broke these rules.

<h2 id="what-we-found">What we found in 342 sitemaps</h2>

We drew 1,000 domains at random from a public list of popular websites. Of those, 342 had a readable sitemap with at least 10 ordinary pages. First, did they give dates?

| Dates in the sitemap | Websites | Share of 342 |
|---|---|---|
| On every page, or nearly every page (95% or more) | 241 | 70% |
| On some pages | 38 | 11% |
| On no pages | 63 | 18% |

Next, we looked at the 272 websites with at least 10 dated pages and asked whether the dates could tell one page from another.

| What the dates looked like | Websites | Share of 272 |
|---|---|---|
| At least 90% of dated pages share one day | 40 | 15% |
| That shared day was within a day of our visit | 22 | 8% |
| At least 90% of dated pages were dated in the past week | 36 | 13% |
| At least one page was dated more than a year ago | 209 | 77% |

The rows overlap, so they do not add up to 100%.

**Put together, at least 103 of the 342 websites (30%) had sitemaps that could not tell you which pages were old.** In the files we read, there were either no dates or nearly the same date everywhere.

A shared date is not always wrong. A small site might really publish everything on launch day, and a redesign can change every page at once. It still cannot help you decide where to start.

<h3 id="shopify-product-dates">On Shopify stores, product dates moved by themselves</h3>

We read the same sitemap files a second time about half an hour later. Of 270 websites we could compare, eight had moved most of their dates forward by about the same half hour. All eight were Shopify stores, and the moving dates were in their product sitemaps.

Ten Shopify stores in our sample had a product sitemap we read twice, 14 files in all. In every file, all the products carried one identical time, and that time was later on the second visit. Dates in the page, collection and blog sitemaps we read from Shopify stores did not move.

We then read a product sitemap twice from three more Shopify stores outside the sample. In all three, every product again shared one time, though some copies were a few hours old. (A fourth online store we tried gave its products no dates.) So if you run a Shopify store, do not use the sitemap to find your oldest products. The dates on its page and blog sitemaps look more useful, but test them first.

### Do the dates match the pages?

Sometimes a page states its own modified date in its code. We opened up to three random dated pages per website and compared the two.

Of 755 pages that opened, 305 stated a modified date we could read. On 254 of those (83%), the sitemap and the page agreed to within a day. On 34 pages the sitemap date was later, and on 17 it was earlier. The gap was longer than 30 days on 44 pages.

Read that as a consistency check, not proof. The same software often writes both dates, so they can agree and both be wrong. The other 450 pages stated no modified date, or one our script could not read.

<h2 id="check-your-sitemap">Check your own sitemap</h2>

You need your sitemap's address. If you do not know it, the [sitemap finder](/tools/sitemap-finder) checks the usual places.

**1. List your pages with their dates.** Enter the address in the free [content inventory tool](/tools/content-inventory) and download the CSV. It has one row per page, with the date in `sitemap_lastmod` and the page's age in `days_since_lastmod`. The tool stops at 2,000 pages and opens up to 10 sitemaps from an index, so a large site's list may be incomplete.

**2. Measure how many pages share one date.** Open the CSV in a spreadsheet and put this formula in an empty cell to the right of the table. If your spreadsheet uses semicolons in formulas, replace the comma with one.

<pre><code>=COUNTIF(C2:C2001,MODE(C2:C2001))/COUNT(C2:C2001)</code></pre>

It finds the most common age in the list and tells you what share of dated pages has it. Format the cell as a percentage. An error can mean that the pages have no dates, or that no two pages share one.

**3. Open three pages you know.** Pick one you edited recently, one you have not touched in a long time, and one in between. Does each date match what you remember, or what your content management system shows? The [last updated checker](/tools/last-updated-checker) shows the dates it finds on a page and, when it can find one, the date in the sitemap.

**4. Decide.**

| What you see | What it probably means | What to do |
|---|---|---|
| Dates are spread out and your three pages match | The dates follow real edits | Sort by date and start with the oldest pages |
| Dates are spread out but your three pages do not match | The dates follow something other than real edits | Do not sort by date; use another signal |
| A large group shares one day | Those pages were probably rebuilt or imported together | Sort the rest by date; check that group separately |
| 90% or more share one day | The date often comes from a rebuild, an import or a launch | Do not sort by date; use another signal |
| Every page was dated today or yesterday | The date may be set each time the site is built or the sitemap is requested | Ask whoever maintains the site to use the real edit date |
| Some pages have no date | Your software may only know the date for some kinds of page | Check the undated pages separately |
| No dates | The option may be off or not supported | Look in your sitemap or SEO plugin settings |

**Prefer the command line?** On macOS or Linux, this counts the pages for each date and shows the most common dates first:

<pre><code>curl -sL https://example.com/sitemap.xml | grep -o '&lt;lastmod&gt;[^&lt;]*' | cut -c10-19 | sort | uniq -c | sort -rn | head</code></pre>

Replace the address with a sitemap that lists pages. If yours is an index that lists other sitemaps, run it on one of those instead. No output can mean no dates, a compressed file, or a site that blocked the request.

We tried the formula and the command on two live sitemaps. One gave the same date for all 40 of its pages, so the formula returned 100%. Ours returned 23% that day.

<h2 id="why-dates-go-wrong">Why the dates go wrong</h2>

The most common mistake is using the date the sitemap was made. When Bing studied `lastmod` in 2023, it [asked webmasters about identical dates](https://blogs.bing.com/webmaster/february-2023/The-Importance-of-Setting-the-lastmod-Tag-in-Your-Sitemap) and found that most came from the day the sitemap was generated, not the day the content changed.

It is an easy mistake to make, because the right date has to come from somewhere. Here is what some common tools say they do. We read their documentation or code on December 22, 2026, but did not test each one. For Shopify, see [what we saw in its product sitemaps](#shopify-product-dates).

- **WordPress:** the built-in sitemap has given [individual posts and the homepage](https://make.wordpress.org/core/2024/03/08/miscellaneous-developer-changes-in-wordpress-6-5/) a date since version 6.5, taken from the last time the post was saved. Saving a tiny fix counts as a change, and so does a new category: we tested [which edits move the WordPress date](/blog/wordpress-last-updated-date). An SEO plugin may replace this sitemap.
- **Next.js:** whatever your code supplies. The [example in the documentation](https://nextjs.org/docs/app/api-reference/file-conventions/metadata/sitemap) uses `new Date()`, the current time, for every page. Copied as it is, the example gives every page the same date and time.
- **Astro:** the [sitemap integration](https://docs.astro.build/en/guides/integrations-guide/sitemap/) adds no date unless you set one. One fixed `lastmod` setting applies to every page.
- **Docusaurus:** the [sitemap plugin](https://docusaurus.io/docs/api/plugins/@docusaurus/plugin-sitemap) leaves dates off by default. Set `lastmod` to `date` to turn them on.
- **Hugo:** a date in the page's own settings, or the [last Git commit](https://gohugo.io/configuration/front-matter/) for the file if you turn on `enableGitInfo`. A commit that reformats every file updates every date.

If your software does not know when a page changed, leave the date out. Google says that is [fine for pages such as a homepage or category page](https://developers.google.com/search/blog/2023/06/sitemaps-lastmod-ping), which mostly collect other pages. No date is more honest than a made-up one.

<h2 id="google-and-bing">Do Google and Bing use lastmod?</h2>

Yes, both use it to help decide when to crawl a page again, and both may ignore it if it looks wrong.

- **Google** uses the value if it is [consistently and verifiably accurate](https://developers.google.com/search/docs/crawling-indexing/sitemaps/build-sitemap), for example when compared with the page itself. It ignores the `priority` and `changefreq` fields.
- **Bing** says it may [disregard the dates](https://blogs.bing.com/webmaster/february-2023/The-Importance-of-Setting-the-lastmod-Tag-in-Your-Sitemap) on a sitemap that always shows the current day.

Neither page says that a newer date alone improves a page's ranking. Changing the date without changing the page gives search engines a reason to stop believing you.

Bing's 2023 study looked at sitemaps it already knew about. Bing found dates in 84% of those sitemaps. Of the ones with dates, it judged 79% correct and 18% wrong, and 3% had dates on only some pages. Our sample and tests are different, so do not read the two results as a trend.

<h2 id="content-reviews">Use the dates for content reviews</h2>

If your dates pass the check, sort by them. The oldest pages are a sensible place to begin, and the CSV already lists them first.

Then remember what the date cannot tell you:

- **A recent date does not mean the page is right.** Someone may have fixed a typo in the first line and missed the old price in the second.
- **An old date does not mean the page is wrong.** A page about your history can stay true for years.
- **No date shows that a person checked the page.** `lastmod` records a change. A review that ends with "still correct" leaves no trace in the sitemap, so keep your own note.

If your dates fail the check, start from facts instead. List what has changed in your organization this year, such as prices, staff or opening hours, and search your site for the old values. [How to find outdated content on your website](/blog/find-outdated-website-content) covers that search and four other methods. For each page you open, the [website content review checklist](/blog/website-content-review-checklist) lists what to look at.

You can also skip dates and review a few pages at a time until you have seen them all. That is how Staleaway, our reminder app, works. You add a sitemap and choose a schedule, and it emails you pages picked at random from the ones you have not reviewed. It does not use `lastmod` to choose them, and it does not check the content for you. Staleaway is paid after a 7-day free trial ([see pricing](/pricing)), and new accounts are by invitation. [Join the waitlist](/waitlist) if you would like the reminders.

<h2 id="method">How we ran the study</h2>

- **Sample:** 1,000 domains drawn at random from the top 100,000 on the [Tranco list 79Z6X](https://tranco-list.eu/list/79Z6X), a public ranking of popular websites.
- **Collection:** on December 22, 2026, our script read each site's robots.txt file, skipped the pages and sitemaps it disallowed, and waited at least a second between requests to the same site. It used the sitemaps named in robots.txt, or three common addresses if there were none, and read up to three page sitemaps per site.
- **Left out:** 627 domains, because they did not respond, refused the script, sent it to another domain, asked for long waits, did not allow scripts to read the sitemap or had no sitemap we could find. We also left out 6 sites with only news sitemaps, which list recent articles by design, and 25 with fewer than 10 pages.
- **Checks:** we compared our reading of 12 sitemaps with a second, stricter parser. The results were identical.

**Limits.** Popular websites are not typical of small ones, and sites that block scripts are missing. On large sites we read only part of the sitemap. The sample is small: for the 15% figure, the 95% confidence range is about 11% to 19%. We can see that dates are identical, but not why.

<h2 id="questions">Questions</h2>

### What does lastmod mean in a sitemap?

It is the date a website says a page last changed. The field is optional. The website's own software fills it in, so it is only as accurate as that software's settings.

### Is lastmod required in a sitemap?

No. Only the page address is required. Leave the date out for pages where you do not know it, rather than filling in today's date.

### Should I update lastmod when I review a page but change nothing?

No. The date should show the last significant change to the page. Record the review in your own spreadsheet or content management system instead.
