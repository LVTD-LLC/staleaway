You do not have to change your website's copyright year every January. Under US law, the year in a copyright notice is the year the work was first published, and notices have been optional for new work since March 1, 1989. If you add to your site every year, a range such as "© 2019–2026" is accurate and easy to understand.

The year is a small job, and you can automate it. Just do not read too much into it. On December 24, 2026, we checked 840 home pages that show one: 13% showed 2025 or earlier, and more than a third of those also showed "2026" somewhere else on the page.

<nav aria-label="On this page">
<p><strong>On this page</strong></p>
<ul>
<li><a href="#what-the-year-means">What the copyright year means</a></li>
<li><a href="#which-year">Which year to show</a></li>
<li><a href="#what-we-found">What we found on 840 home pages</a></li>
<li><a href="#update-automatically">Update the year automatically</a></li>
<li><a href="#check-in-january">Check it in January</a></li>
<li><a href="#what-matters-more">Dates that matter more than the footer</a></li>
<li><a href="#method">How we ran the check</a></li>
<li><a href="#questions">Questions</a></li>
</ul>
</nav>

<h2 id="what-the-year-means">What the copyright year means</h2>

A copyright notice tells people who claims the rights to a work. In the United States it has [three parts](https://www.copyright.gov/circs/circ03.pdf): the symbol © or the word "Copyright", the year of first publication, and the owner's name.

Three points settle most footer questions:

- **The notice is optional.** The US Copyright Office says it is optional for works published on or after March 1, 1989. In the United Kingdom, [marking your work or not](https://www.gov.uk/copyright) "does not affect the level of protection you have".
- **It can still help.** In the US, a proper notice may prevent someone you sue from reducing the damages by saying they copied your work innocently.
- **The year is about publication, not today's date.** For a new version that builds on earlier material, [US law](https://www.law.cornell.edu/uscode/text/17/401) accepts the year that new version was first published. The UK government's advice is to show the year of creation.

So a new year fits when you have published something new. Turning 2026 into 2027 on a site nobody has touched does not make its content new.

This is general information, mostly about US and UK rules. If you are in a dispute, or registering a work, ask a lawyer.

<h2 id="which-year">Which year to show</h2>

| Footer | Use it when | Keep in mind |
|---|---|---|
| © 2019–2026 Example Co. | You add or revise content every year | The second year needs updating, by hand or by code |
| © 2019 Example Co. | The site is finished, archived or rarely changed | Some visitors may think nobody looks after the site |
| © 2026 Example Co. | Everything on the site is new this year | It hides how long your older pages have been public |
| © Example Co. | You want nothing to maintain | It leaves out the year, so it is not the full US form of notice |

For most active sites, we would use the range. Where notice is optional, the US Copyright Office says owners [can use any form of notice they wish](https://www.copyright.gov/circs/circ03.pdf). The first year is when the site first went public. The second is the last year you published something new.

<h2 id="what-we-found">What we found on 840 home pages</h2>

We opened the home pages of websites picked at random from a list of the million most popular, and read the latest year in each copyright notice. With a week of 2026 left, this is what 840 pages with a dated notice showed:

| Latest year shown | Home pages | Share of 840 |
|---|---|---|
| 2026 | 723 | 86% |
| 2025 | 41 | 5% |
| 2024 or earlier | 71 | 8% |
| 2027 | 5 | 1% |

Another 560 home pages had no dated notice that we could find. Leaving the year out is common too.

**An old year does not always mean an abandoned site.** Of the 112 pages that showed 2025 or earlier, 42 also showed "2026" elsewhere on the page. Many of those had this month's news, product reviews or events. A few only had a clock or today's date. Most of these sites were clearly still being updated, even though the footer showed an older year.

**A current year is not proof of care either.** Five pages already said 2027. And a year filled in by code changes on January 1 even if nobody has opened the site since spring.

The same goes when you are the visitor. If you need to know how old someone else's page is, do not use the footer. Look for a date on the article itself, or try our free [last updated checker](/tools/last-updated-checker). If you need a date for a citation, CiteGuild explains [how to find a page's publication date](https://citeguild.com/blog/find-web-page-publication-date) and when to record it as undated.

<h2 id="update-automatically">Update the year automatically</h2>

Automate the second year of the range and type the first one yourself. In each example, replace 2019 and Example Co. with your own details.

### Any site where you can edit the HTML

<pre><code>&lt;p&gt;&amp;copy; 2019–&lt;span id="copyright-year"&gt;2026&lt;/span&gt; Example Co.&lt;/p&gt;
&lt;script&gt;
  document.getElementById("copyright-year").textContent = new Date().getFullYear();
&lt;/script&gt;</code></pre>

Keep a real year where the example has 2026. Anyone whose browser does not run the script sees that year instead of a gap.

We ran this in Chromium with the clock set to December 31, 2026 and January 1, 2027, and it showed the right year each time. With JavaScript turned off, it stayed at 2026. The year comes from the visitor's own clock, so for a few hours around New Year people in different time zones see different years.

### WordPress

This needs access to your site's files. If you have not done that before, ask your host or developer, or type the year by hand.

Save this as `current-year-shortcode.php` in your `wp-content/plugins` folder, then activate "Current year shortcode" on the Plugins screen:

<pre><code>&lt;?php
/**
 * Plugin Name: Current year shortcode
 */
add_shortcode( 'current_year', function () {
	return wp_date( 'Y' );
} );</code></pre>

Then write your footer text like this:

<pre><code>© 2019–[current_year] Example Co.</code></pre>

We tested it on WordPress 7.2 in a normal paragraph, both in page content and in a block theme's footer. We did not test it in other themes' footer settings, and some may show the shortcode as plain text. It uses the time zone in your WordPress settings. If you would rather build a block, WordPress has a [copyright date block tutorial](https://developer.wordpress.org/block-editor/getting-started/tutorial/).

### Shopify

Check your theme first. Shopify's Dawn theme [already prints the current year](https://github.com/Shopify/dawn/blob/main/sections/footer.liquid) in its footer. In a theme file, the code is:

<pre><code>&amp;copy; 2019–{{ 'now' | date: '%Y' }} {{ shop.name }}</code></pre>

Shopify notes that this date is set [when the page was last rendered](https://shopify.dev/docs/api/liquid/filters/date), so a stored copy can be a little behind. We tested the date part with LiquidJS, a separate version of the Liquid language, not in a live store.

### Hugo and other static sites

In a Hugo template, use:

<pre><code>&amp;copy; 2019–{{ time.Now.Year }} Example Co.</code></pre>

A static site writes the year into the page when it is built. We built the same Hugo page with the clock set to each date: the December 31 build said 2026 and the January 1 build said 2027. The old files do not change by themselves. **Rebuild and publish the site after New Year**, or use the script above.

### Squarespace and Wix

We read the documentation for these two but did not test them.

- **Squarespace:** the simple way is to [edit the footer](https://support.squarespace.com/hc/en-us/articles/205816028-Edit-your-site-s-footer) and type the new year. You can also put the HTML example above in a [code block](https://support.squarespace.com/hc/en-us/articles/206543167-Add-custom-code-to-a-page-with-code-blocks). Set the block's mode to HTML. Squarespace says JavaScript in code blocks needs the Core, Plus or Advanced plan. The code may not appear while you are logged in, so check the page in a private window.
- **Wix:** edit the footer text by hand, or ask a developer to set it with site code. Wix lets code change the [text of a text element](https://dev.wix.com/docs/velo/velo-only-apis/$w/text/text).

<h2 id="check-in-january">Check it in January</h2>

1. **Open your home page in a private window** on January 2, when it is the new year in every time zone.
2. **Open one page of each other type:** an article, a product, a contact form. They may use different footers.
3. **If you see the old year, clear the site's cache** or rebuild the site, then look again. A cache is a stored copy of a page, and it can keep last year's footer.
4. **Look outside the website.** Email templates, PDFs and a separate shop or help center often have their own footer.

Leave your sitemap dates alone. Google says a change to the copyright date is [not a significant update](https://developers.google.com/search/docs/crawling-indexing/sitemaps/build-sitemap) to a page. Our guide to [sitemap lastmod dates](/blog/sitemap-lastmod) explains what does count.

<h2 id="what-matters-more">Dates that matter more than the footer</h2>

A visitor loses little if your footer says 2025. They lose a trip if your opening hours do. While you are fixing the year, look for these:

| Look for | Ask |
|---|---|
| Holiday hours and closure notices | Is the holiday over? |
| Prices, fees and delivery costs | Did anything change on January 1? |
| Events, offers and deadlines | Has the date passed? |
| Forms, reports and price lists for a named year | Is there a newer one? |
| Staff, board and contact names | Do they all still work here? |
| "This year", "next year" and "new for 2026" | Is it still true in 2027? |

To find last year's mentions, search Google for your own domain and the year:

<pre><code>site:example.com "2026"</code></pre>

Google does not list every page, so treat the results as a start. Not every result needs a fix, because a news story from 2026 should keep its date. [How to find outdated content on your website](/blog/find-outdated-website-content) covers four more ways to look, and the [website content review checklist](/blog/website-content-review-checklist) shows what to check on each page.

No script can do this part. The footer year only needs a clock, but someone has to read the pages. If once a year is too rare, Staleaway, our reminder app, emails you a few pages from your sitemap on a schedule you choose, so you can check them yourself. It does not update your footer or check the content for you. It is paid after a 7-day free trial ([see pricing](/pricing)), and new accounts are by invitation. [Join the waitlist](/waitlist) if you would like the reminders.

<h2 id="method">How we ran the check</h2>

- **Sample:** 2,500 domains drawn at random from the top million on the [Tranco list 79Z6X](https://tranco-list.eu/list/79Z6X), a public ranking of popular websites.
- **Collection:** on December 24, 2026, our script read each site's robots.txt file and then its home page, if robots.txt allowed it. We got a readable home page from 1,429 sites. The rest did not respond, returned an error, refused the script, did not allow it or sent it to another domain.
- **Reading the year:** we took the latest year next to "©", "(c)" or "Copyright". We then tried 495 pages in a real browser, including every page with an older year, because a script can change the year after the page loads. On 82 pages, the year we counted appeared only after scripts ran.
- **Left out:** 21 pages we could not confirm in the browser, and 8 where the only notice belonged to someone else, had no end year, or was not a copyright year.
- **Checked by eye:** we read every notice we counted as 2025 or earlier. We also read 70 random notices counted as 2026: 68 were right, one was a parked domain and one was a different date next to the symbol.

**Limits.** We looked only at home pages. Popular sites are not typical of small ones, and sites that block scripts are missing. We read 282 of the 560 undated pages only as raw code, not in a browser, so some may show a year that a script adds. For the 13% figure, the 95% confidence range is about 11% to 16%. An old year is also not always a mistake, because a finished site can rightly keep the year it was published.

<h2 id="questions">Questions</h2>

### Do I need a copyright notice on my website?

Not for protection in the US or the UK. In the US, notices have been optional for works published since March 1, 1989. A notice still tells people who owns the content and whom to ask for permission.

### Should the footer show the first year or the current year?

Show both if you keep publishing, for example 2019–2026. If the site has not changed since it was published, the first year alone is accurate.

### Does updating the copyright year help SEO?

We found nothing in Google's documentation that says it does. Google's sitemap guidance says that an update to the copyright date is not a significant change to a page.
