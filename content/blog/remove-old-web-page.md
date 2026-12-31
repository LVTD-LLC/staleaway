When you remove an old page, choose what its address should do next. If another page on your site now does the same job, redirect the old address to that page. If nothing replaces it, let the address answer "404 not found" or "410 gone". A 404 is fine for most sites.

Do not send every removed page to your home page. People who followed a link to a 2024 event do not find out that it is over. They just land somewhere they did not ask for.

<nav aria-label="On this page">
<p><strong>On this page</strong></p>
<ul>
<li><a href="#choose">Redirect, 404 or 410: how to choose</a></li>
<li><a href="#before">Before you remove the page</a></li>
<li><a href="#wordpress">What WordPress does when you delete a page</a></li>
<li><a href="#set-up">Set up a redirect or a 410</a></li>
<li><a href="#check">Check the old address</a></li>
<li><a href="#google">Remove the page from Google</a></li>
<li><a href="#what-we-found">What 269 websites do with a missing page</a></li>
<li><a href="#questions">Questions</a></li>
</ul>
</nav>

<h2 id="choose">Redirect, 404 or 410: how to choose</h2>

| Your situation | What the old address should do |
|---|---|
| The page moved, or you merged it into another page | Permanent redirect (301) to that page |
| A newer page answers the same question, such as this year's price list | Permanent redirect (301) to the newer page |
| Nothing on your site replaces it | 404, or 410 if you can set it easily |
| The page is only gone for now, such as a seasonal menu | Keep the page and say when it returns, or use a temporary redirect (302) |
| It is old, but people still look it up, such as a past report | Keep it, and add a line at the top that links to the current one |

The test for a redirect is simple: would someone who clicked the old link be satisfied with the new page? If not, a clear "not found" page with a search box or a few useful links is kinder.

**404 and 410 say almost the same thing.** 404 means the page was not found. 410 means it was removed on purpose and is probably not coming back. The [web standard](https://www.rfc-editor.org/rfc/rfc9110.html#name-410-gone) says to use 404 if you do not know whether the removal is permanent. Google's documentation says that [all errors in the 400s, except 429, are treated the same](https://developers.google.com/crawling/docs/troubleshooting/http-status-codes): the address drops out of its index, and Google visits it less and less often. A 410 is tidy, but it is not worth buying a plugin for.

<h2 id="before">Before you remove the page</h2>

1. **Save what is still useful.** If two paragraphs are still true, move them to the page that stays. Then redirect.
2. **See who still visits.** Look at the page in your visitor statistics and in Search Console. A page with steady visits may need an update, not a removal.
3. **Find the links that point to it.** Check your menus, other pages, email templates, printed QR codes and social profiles. Our free [website text search](/tools/website-text-search) finds pages that mention the old page by name. It reads visible words, so it does not find an address hidden behind a link.
4. **Write the decision down.** Note the old address, where it goes now, and the date. The free [content audit template](/tools/content-audit-template) has columns for this.

If you are still deciding which pages are out of date, start with [how to find outdated content on your website](/blog/find-outdated-website-content).

<h2 id="wordpress">What WordPress does when you delete a page</h2>

We tested this on December 31, 2026 in a new WordPress 7.2 site with no plugins added and addresses set to "Post name". We made a few pages and posts, removed or renamed them with a script that calls WordPress's own functions, and opened the old addresses as a visitor who is not logged in.

| What we did | What the old address did |
|---|---|
| Moved a page or a post to the Trash | 404 |
| Switched a page back to draft | 404 |
| Made a page private | 404 |
| Changed the address of a **post** | 301 redirect to the new address |
| Changed the address of a **page** | 404, with no redirect |
| Moved /volunteer/ to the Trash while /volunteer-handbook/ was still public | 301 redirect to /volunteer-handbook/ |

Two of these can catch you out:

- **Renaming a page breaks its old address.** WordPress remembers old addresses [for posts, but not for pages](https://developer.wordpress.org/reference/functions/wp_check_for_changed_slugs/). If you rename a page, add the redirect yourself.
- **WordPress may guess.** When an address is missing, WordPress [looks for a public page or post whose address starts the same way](https://developer.wordpress.org/reference/functions/redirect_guess_404_permalink/) and redirects there. Sometimes that helps. Sometimes a removed page now leads to one on a different subject. Always open the old address after you delete a page.

WordPress took the removed pages out of its built-in sitemap for us. An SEO or caching plugin may behave differently.

<h2 id="set-up">Set up a redirect or a 410</h2>

Most website builders and many SEO plugins have a redirects screen. Squarespace, for example, calls it [URL mappings](https://support.squarespace.com/hc/en-us/articles/205815308-URL-mappings), and the old page has to be deleted, disabled or renamed before a 301 works. Enter the old address, then the new one, and choose 301 or "permanent".

A 404 needs no setup on most sites. You delete the page, and that is what the address does. A 410 usually takes a little code.

### WordPress: answer 410 for the pages you list

Save this as `wp-content/mu-plugins/gone.php` and put your own old addresses in the list. Use everything after your domain name, with a slash at both ends, such as `/2024/05/spring-news/`. Create the `mu-plugins` folder if it is not there.

Try it on a test copy of your site first if you have one. A typo here can stop the whole site from loading, so make sure you can reach your files through your host or FTP. To undo it, delete `gone.php`.

<pre><code>&lt;?php
// Old addresses that should answer 410 Gone.
add_action( 'template_redirect', function () {
    $gone = array( '/summer-camp-2024/', '/volunteer/' );
    $path = trailingslashit( wp_parse_url( $_SERVER['REQUEST_URI'], PHP_URL_PATH ) );
    if ( is_404() &amp;&amp; in_array( $path, $gone, true ) ) {
        status_header( 410 );
        remove_action( 'template_redirect', 'redirect_canonical' );
    }
}, 1 );</code></pre>

Visitors still see your theme's normal "not found" page. In our test, both listed addresses answered 410, including /volunteer/, which WordPress had been redirecting. Other missing pages still answered 404.

### Apache and nginx

We did not run these two. They follow the documentation for [Apache](https://httpd.apache.org/docs/current/mod/mod_alias.html#redirect) and [nginx](https://nginx.org/en/docs/http/ngx_http_rewrite_module.html#return). In an Apache `.htaccess` file:

<pre><code>Redirect permanent "/old-prices" "/prices"
Redirect gone "/summer-camp-2024"</code></pre>

Apache applies these lines to everything below the address too, so `/old-prices/2023` would go to `/prices/2023`, and `/summer-camp-2024/photos` would also answer 410. In an nginx server block, `location =` matches one exact address, so add a second line for `/old-prices/` if your addresses end in a slash:

<pre><code>location = /old-prices { return 301 /prices; }
location = /summer-camp-2024 { return 410; }</code></pre>

<h2 id="check">Check the old address</h2>

Open it in a private browser window, where you are not logged in. Then check the code the server sends, because a page can say "not found" and still report success. On a Mac or Linux computer, run this in a terminal. On Windows, type `curl.exe` instead of `curl`:

<pre><code>curl -I https://www.example.com/old-page/</code></pre>

The first line shows 301, 404 or 410. For a redirect, the `location` line shows where it leads. If you would rather not use a terminal, paste the address into our free [last updated checker](/tools/last-updated-checker). It tells you when an address is missing or redirects.

Then finish the job:

- Change links on your own site so they point straight to the new page.
- Make sure your sitemap no longer lists the old address. The [content inventory tool](/tools/content-inventory) shows what it lists today.
- Keep the redirect. Google suggests [as long as possible, and generally at least a year](https://developers.google.com/search/docs/crawling-indexing/site-move-with-url-changes).

<h2 id="google">Remove the page from Google</h2>

For an ordinary old page, do nothing more. Google finds the 404, 410 or redirect on its next visits, and its help page says there is [no need to request an urgent update](https://support.google.com/webmasters/answer/9689846) for old pages that return 404.

If the page showed something it should not have, such as private details, delete the content first, including any images or PDFs. In WordPress, those files stay in the Media Library at their own addresses until you delete them there. Then use the [Removals tool](https://search.google.com/search-console/removals) in Search Console. It hides the address from Google's results for about six months, usually within a day. It does not delete the page from the web, and the page can come back in search if it is still there when the time is up.

Do not block a removed page in robots.txt. That stops Google from opening the address, so it cannot see that the page is gone.

<h2 id="what-we-found">What 269 websites do with a missing page</h2>

On December 31, 2026 we asked 269 websites for a page that had never existed. A site that handles missing pages well answers 404.

| What the site did | Websites | Share |
|---|---|---|
| Answered 404 | 245 | 91% |
| Sent the visitor to its home page | 10 | 4% |
| Showed a "not found" message or its normal page, but reported success (200) | 13 | 5% |
| Sent the visitor to another page | 1 | under 1% |

So about one in 11 gave an answer that hides the problem. Google calls a "not found" page that reports success a [soft 404](https://developers.google.com/search/docs/crawling-indexing/troubleshoot-crawling-errors#soft-404-errors), and leaves it out of search. The cost to you is that broken links are harder to notice: most link checkers look at the code, not the words.

We also opened up to ten random pages that each sitemap had listed nine days earlier. On 18 of the 279 sites that gave us a clear answer, at least one of those pages was gone, and 14 of the 18 still listed a missing page when we read the sitemap again. Every missing page answered 404. Not one used 410.

**How we did it.** The websites come from [our December check of sitemap dates](/blog/sitemap-lastmod): we drew 1,000 sites at random from the 100,000 most popular, and 342 had a sitemap we could read with at least ten ordinary pages. We left out sites that blocked our script, did not allow it, had a home page that did not open, or gave no clear answer. We opened every address that reported success again in a real browser, and used what the browser showed. We asked each site for one made-up address, so a site may treat other missing pages differently. Popular sites are not typical of small ones.

## Make removal part of a routine

Old pages pile up because nobody is asked to look at them. Decide on a few pages at a time: keep, update, merge or remove. The [website content review checklist](/blog/website-content-review-checklist) covers what to read for.

Staleaway, our app, emails you a few pages from your sitemap on a schedule you choose, so the old ones come up while there is still time to decide. It does not delete pages or set up redirects. It is paid after a 7-day free trial ([see pricing](/pricing)), and new accounts are by invitation. [Join the waitlist](/waitlist) if you would like the reminders.

<h2 id="questions">Questions</h2>

### Is 410 better than 404 for SEO?

Not in a way Google documents. Its documentation says errors in the 400s, except 429, are treated the same, so both take the page out of the index over time. Use 410 if it is easy to set and you are sure the page is not coming back.

### Should I redirect a deleted page to the home page?

Only if the home page really answers what the old page answered, which is rare. Google advises against redirecting many old addresses to one unrelated page such as the home page, and may treat it as a soft 404.

### How long should I keep a redirect?

As long as you can. Google suggests at least a year in general. Links in old emails, documents and other websites can last much longer than that.
