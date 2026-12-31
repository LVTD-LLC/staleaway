To find outdated content on your website, collect candidates from five places: a page list sorted by last-modified date, a search of your own site for past years and time-bound words, a search for facts you know have changed, pages whose search traffic has dropped, and the people who answer visitors' questions. Then open each candidate and confirm it. An old date does not prove a page is wrong, and a recent date does not prove it is right.

This guide works on a site of any size without a crawler or a paid audit tool. You need a way to see your published pages and a place to write down what you find.

<nav aria-label="On this page">
<p><strong>On this page</strong></p>
<ul>
<li><a href="#warning-signs">Signs a page may be out of date</a></li>
<li><a href="#five-ways">Five ways to find outdated pages</a></li>
<li><a href="#what-signals-prove">What each method finds and misses</a></li>
<li><a href="#triage">Decide what to do with each page</a></li>
<li><a href="#prevent">Keep outdated pages from piling up</a></li>
<li><a href="#questions">Questions</a></li>
</ul>
</nav>

<h2 id="warning-signs">Signs a page may be out of date</h2>

Outdated content is a page that tells a visitor something that is no longer true or no longer useful. The most common signs are easy to spot once you look for them:

- **Past dates presented as future ones:** "Our 2024 workshop opens for registration soon."
- **Time-bound words:** "new", "upcoming", "coming soon", "this year", "currently", "latest", "recently launched".
- **Facts that change:** prices, opening hours, addresses, phone numbers, staff names, eligibility rules, deadlines and product names.
- **Links to things that moved:** a retired PDF, a discontinued product, a partner that renamed itself, a form that now leads somewhere else.
- **Instructions that no longer match the screen:** steps that name buttons or menus your software has since changed.
- **A long time since anyone looked:** no change in a year or two. This is a reason to check, not a verdict.

The last sign is the one most tools sort by, and the weakest on its own. A contact page last edited three years ago can be perfectly correct. A page edited last week can still carry an old price in its second paragraph.

<h2 id="five-ways">Five ways to find outdated pages</h2>

### 1. Sort your pages by their last-modified date

Start with a list of your published pages and the date each one last changed. If your website has an XML sitemap, the free [content inventory tool](/tools/content-inventory) lists its page addresses with the `lastmod` date the sitemap states, oldest first. Enter your website and download the list as a CSV, or as an Excel [content audit template](/tools/content-audit-template) with columns for the owner, the decision and the next check date. If the tool finds no sitemap, the [sitemap finder](/tools/sitemap-finder) shows where it looked.

Your content management system may offer the same view. Some do it directly: the State of Iowa's Drupal websites include an [Outdated Content list](https://dxtraining.iowa.gov/outdated-content) of items that have not been updated in two years or more.

Treat these dates with care. Google says it uses `lastmod` when the value is [consistently and verifiably accurate](https://developers.google.com/search/docs/crawling-indexing/sitemaps/build-sitemap), and that it should reflect the last significant change to the page, not a minor edit such as [updating the copyright year](/blog/website-copyright-year). Some platforms set every page to the date of the last site rebuild; others leave the date out. Before trusting the order, open two or three pages and check that their dates make sense. The [last updated checker](/tools/last-updated-checker) lists the dates it finds for a single page and points out doubtful ones. In our check of 342 websites, at least 30% had a sitemap with no dates or nearly the same date on every page; [how to tell if your sitemap's lastmod dates are reliable](/blog/sitemap-lastmod) shows a five-minute test.

### 2. Search your site for past years and time-bound words

Search engines can do a rough full-text scan for you. In Google, combine the [`site:` operator](https://developers.google.com/search/docs/monitor-debug/search-operators/all-search-site) with a phrase:

<pre><code>site:example.com "2024"
site:example.com "coming soon"
site:example.com "this year"
site:example.com "upcoming"</code></pre>

Replace `example.com` with your domain and repeat for each recent year. Google notes that `site:` results are not exhaustive, and they only include pages it has indexed, so a page missing from the results has not been cleared. To read the live pages instead of Google's index, use the [website text search](/tools/website-text-search). If your site has its own search box, run the same words there; it may cover pages Google does not show.

### 3. Search for facts you know have changed

This is the most reliable method, and the one most audits skip. Instead of starting from pages, start from changes. Write down what has changed about your organization in the past year or two:

- a new address, phone number or opening hours
- a price, fee or plan that changed
- a person who left or a team that was renamed
- a product, service or program that was discontinued or renamed
- the way you describe what you do, such as an old tagline
- a policy, deadline or eligibility rule that was revised

Then search your site for each **old** value: the old street name, the old price, the former manager's name, the retired product. Every hit is a page that is almost certainly wrong. The free [website text search](/tools/website-text-search) looks for up to 10 old values at once on the pages in your sitemap and shows the words around each one. An old phone number on a page nobody has visited in months is still an error the next visitor might act on.

If you use an AI assistant, it can compare the same list of changes with your page text. We tested that in [how to review your website content with Claude](/blog/review-website-content-with-claude).

### 4. Compare search traffic between two periods

If your site is in Google Search Console, open the [Performance report](https://support.google.com/webmasters/answer/7576553), choose Compare in the date filter to [set two periods side by side](https://support.google.com/webmasters/answer/17011165), such as the last three months and the same months a year earlier, and look on the Pages tab for the pages whose clicks or impressions fell the most. A drop can mean searchers moved to fresher results. It can also mean seasonality, a ranking change or a page that was always low-traffic, so use it to pick pages to read, not as proof that they are out of date.

### 5. Ask the people who answer questions

Whoever answers your email, phone or support queue knows which pages cause confusion. "The website still says we open at nine" is a finding no tool will produce. Ask them for the last few corrections they had to give and which page caused each one.

<h2 id="what-signals-prove">What each method finds and misses</h2>

<table>
<thead>
<tr><th scope="col">Method</th><th scope="col">Good at finding</th><th scope="col">Misses</th></tr>
</thead>
<tbody>
<tr><td>Page list sorted by date</td><td>Pages nobody has touched for a long time</td><td>Recent pages with old facts; sites whose dates are build dates or missing</td></tr>
<tr><td>Year and phrase search</td><td>Visible dates and "new" or "upcoming" wording</td><td>Unindexed pages; outdated facts written without a date</td></tr>
<tr><td>Changed-fact search</td><td>Pages that are definitely wrong</td><td>Changes nobody wrote down</td></tr>
<tr><td>Search Console comparison</td><td>Pages losing search visibility</td><td>Pages without search traffic; the reason for a drop</td></tr>
<tr><td>Questions from visitors</td><td>Errors that are already confusing people</td><td>Pages few people read</td></tr>
</tbody>
</table>

No single method covers everything. On a small site, the changed-fact search plus a date-sorted list usually gives you a short, useful list in an afternoon. On a larger site, run the phrase search across sections and hand each section's list to its owner.

<h2 id="triage">Decide what to do with each page</h2>

Open each candidate and read it as a visitor would. Then record one of four decisions:

- **Keep:** the page is still accurate. Note that you checked it and when.
- **Update:** fix the wrong facts, remove expired wording and check the main link or form still works.
- **Redirect:** the page is obsolete, but a current page serves the same need. Send visitors there.
- **Remove:** nothing replaces it and nobody needs it. Check first whether other pages link to it.

For the last two, [how to remove an old web page](/blog/remove-old-web-page) explains when to use a redirect, a 404 or a 410, and what WordPress does by itself.

For legal, medical, financial or safety information, ask a qualified person to confirm the update before you publish it.

**A fictional example.** A small nonprofit runs the changed-fact search, the phrase search and a date-sorted page list on its 40-page site. It writes down five candidates:

<table>
<thead>
<tr><th scope="col">Page</th><th scope="col">Signal</th><th scope="col">Decision</th></tr>
</thead>
<tbody>
<tr><td>Contact</td><td>Old phone number found by changed-fact search</td><td>Update today</td></tr>
<tr><td>Summer camp 2024</td><td>Past year in the title</td><td>Redirect to the current programs page</td></tr>
<tr><td>Volunteer FAQ</td><td>"Coming soon: online sign-up" (sign-up launched last year)</td><td>Update the answer and link the form</td></tr>
<tr><td>Our history</td><td>Not edited in three years</td><td>Keep; still accurate</td></tr>
<tr><td>Annual report 2021</td><td>Old year</td><td>Keep as an archive; add a link to the newest report</td></tr>
</tbody>
</table>

Two of the five candidates needed no change. The page that mattered most, the contact page, was found by searching for the old phone number, not by its date.

For the page-by-page checks, use the [website content review checklist](/blog/website-content-review-checklist). It covers facts, links, the visitor's next step and how to record what you decided.

<h2 id="prevent">Keep outdated pages from piling up</h2>

A one-time cleanup leaves you with an accurate site for a while. Pages go out of date again as your organization changes, so the lasting fix is a small, regular review habit:

- **Update pages when the fact changes.** When you change your hours or prices, run the changed-fact search the same day.
- **Review a few pages on a schedule.** Reviewing three pages a week covers a 40-page site in about three months. The [content review workload planner](/tools/content-review-planner) helps you pick a batch size you can keep up with.
- **Watch the pages you depend on.** If a page repeats facts from another source, such as a partner's prices or a government rule, the [comparison of content review and change monitoring](/blog/content-review-vs-change-monitoring) explains when an alert on that source helps.

Staleaway is our app for the schedule part. It is paid after a 7-day free trial ([see pricing](/pricing)), and new accounts are by invitation. Add your sitemap, choose a daily, weekly or monthly cadence and how many pages you want each time, and Staleaway emails you pages to review, picked at random from the ones you have not reviewed yet. You still read each page and make changes in your own publishing system; opening a review link marks the page as reviewed but does not check the content for you. [Join the waitlist](/waitlist) if a regular reminder would help.

<h2 id="questions">Questions</h2>

### How do I know if my website content is outdated?

Look for past dates, words like "new" or "upcoming", and facts that have changed, such as prices, hours, addresses and staff names. Search your site for each old value. Then read the page: content is outdated when it would mislead or fail a visitor today, not just because it is old.

### How can I find pages that no longer match our current product messaging?

Take two or three exact phrases from the old messaging: the former tagline, the old product name, a feature you removed or an audience you no longer serve. Search your site for each one and open every page that still contains it. This finds copied wording but not pages that say the old thing in new words, so also read your home, product, pricing and about pages next to the current messaging.

### Does an old last-modified date mean a page is outdated?

No. An old date tells you nobody has changed the page for a while, which makes it worth checking. Many pages stay accurate for years, and some platforms report build dates instead of real edit dates.

### Should I delete outdated content?

Not always. Update pages that still serve a need, redirect obsolete pages to a current page that does the same job, and remove a page only when nothing replaces it and nothing important links to it.
