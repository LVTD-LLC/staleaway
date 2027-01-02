WordPress stores two dates for every post: when it was published and when it was last saved. Most themes show only the first. To show the second, add the **Modified Date** block to your post template, or use the short piece of code below.

Before you do, know what moves that date. We tested it in WordPress 7.2 on January 2, 2027. Changing a category gave an old post today's date. Changing the opening hours in a block shared by several pages did not, although visitors saw different text.

<nav aria-label="On this page">
<p><strong>On this page</strong></p>
<ul>
<li><a href="#block">Show the date with a block</a></li>
<li><a href="#code">Show the date with code</a></li>
<li><a href="#what-changes-it">What changes the date, and what does not</a></li>
<li><a href="#keep-the-date">Keep the date when you make a small edit</a></li>
<li><a href="#updated-or-checked">"Last updated" does not mean "checked"</a></li>
<li><a href="#method">How we tested</a></li>
<li><a href="#questions">Questions</a></li>
</ul>
</nav>

<h2 id="block">Show the last updated date with a block</h2>

Use this if your theme is a block theme, which means you have **Appearance → Editor** in your dashboard. No plugin is needed.

1. Open **Appearance → Editor → Templates** and choose the template your posts use, usually **Single Posts**.
2. Select the existing date, open its three-dot menu and choose **Add after**. In the new empty block, type `/modified date` and press Enter. This adds the [Modified Date block](https://wordpress.org/documentation/article/post-modified-date-block/).
3. In the block's settings, turn off **Default format**. Under **Choose a format**, pick **Custom**, then paste the line below into the box that appears.
4. Save, then open one post you have edited and one you have not.

<pre><code>\L\a\s\t \u\p\d\a\t\e\d: F j, Y</code></pre>

That prints "Last updated: January 2, 2027". The backslashes tell WordPress to print the letters as they are instead of reading them as date codes.

**Why not type "Last updated" in front of the block?** Because the block is empty on a post that has not been edited since it was published, and your words are not. In our test, those posts showed "Last updated" followed by nothing. With the label inside the format, the label and the date appear and disappear together.

One thing the block does not do is ignore quick fixes. If you publish a post and correct it an hour later, readers see the same day twice.

For pages, repeat the steps in the **Pages** template. Many themes show no date on pages at all, and for an "About us" page that is often fine.

<h2 id="code">Show the last updated date with code</h2>

Use this if your theme has no site editor, or if you want to leave out same-day fixes. Put it in a child theme's `functions.php` or in a code snippets plugin, and try it on a copy of your site first. A mistake in `functions.php` can take the whole site down, so make a backup and know how to undo the change. We tested the code with WordPress's default block theme, not with an older classic theme, so check a few posts after you add it.

<pre><code>add_filter( 'the_content', function ( $content ) {
    if ( ! is_singular( 'post' ) || ! in_the_loop() || ! is_main_query() ) {
        return $content;
    }
    // Compare days, so a fix made an hour after publishing shows nothing.
    if ( get_the_modified_date( 'Ymd' ) &lt;= get_the_date( 'Ymd' ) ) {
        return $content;
    }
    return '&lt;p class="last-updated"&gt;Last updated: ' . esc_html( get_the_modified_date() ) . '&lt;/p&gt;' . $content;
} );</code></pre>

It adds a line above the text of each post that was edited on a later day than it was published. To include pages, change `'post'` to `array( 'post', 'page' )`.

Some examples online only check whether the two dates are different. That goes wrong with scheduled posts. When you schedule a draft on Monday for Friday, WordPress keeps Monday as the last saved date, so the post would say it was updated four days before it was published. The code above checks which date is later, and so does the block.

<h2 id="what-changes-it">What changes the date, and what does not</h2>

We gave a set of posts the date March 10, 2026, did one thing to each, and looked at the date again.

| What we did to the post | Did the last updated date move? |
|---|---|
| Changed the text | Yes |
| Changed only the category | Yes |
| Added a featured image | Yes |
| Opened Quick Edit and pressed Update without changing anything | Yes |
| Added a category with Bulk edit | Yes |
| Changed the publication date | Yes |
| Restored an older version from the revisions | Yes |
| Switched it to draft and published it again | Yes |
| Moved it to the Trash and restored it (it comes back as a draft) | Yes |
| Added a comment | No |
| Changed an extra field (a "custom field") without saving the post, as some plugins do | No |
| Changed the text of a synced pattern the post uses | **No** |

Two rows deserve a second look.

**Tidying up makes old posts look new.** Put 50 old posts in a new category with Bulk edit and all 50 say they were updated today. The same date goes into WordPress's own sitemap, so [search engines see it too](/blog/sitemap-lastmod).

**Shared text can change without a trace.** A synced pattern is a block you write once and use on many pages, such as opening hours or a price note. We changed "Open 9 to 5" to "Open 10 to 4" in one. The post showed the new hours and kept its March date. The opposite is the real risk: if the shared text is out of date, no page's date will tell you.

<h2 id="keep-the-date">Keep the date when you make a small edit</h2>

WordPress has no switch for this. You have two options.

**A plugin, if you want to decide each time.** [WP Last Modified Info](https://wordpress.org/plugins/wp-last-modified-info/) is free and adds a "Lock Modified Date" setting to each post. We tested version 1.9.10: with the lock on, two text edits left the date alone, and with the lock off the next edit moved it. Its page says you can also enter a date by hand, which we did not test. Remember to unlock a post before a real update.

**Code, if you want a rule.** This keeps the old date unless the title, the text or the excerpt of a published post changes:

<pre><code>add_filter( 'wp_insert_post_data', function ( $data, $postarr, $unsanitized, $update ) {
    $old = $update ? get_post( $postarr['ID'] ) : null;
    if ( ! $old || 'publish' !== $old-&gt;post_status || 'publish' !== $data['post_status'] ) {
        return $data;
    }
    foreach ( array( 'post_title', 'post_content', 'post_excerpt' ) as $field ) {
        if ( wp_unslash( $data[ $field ] ) !== $old-&gt;$field ) {
            return $data; // The words changed, so let the date move.
        }
    }
    $data['post_modified']     = $old-&gt;post_modified;
    $data['post_modified_gmt'] = $old-&gt;post_modified_gmt;
    return $data;
}, 10, 4 );</code></pre>

With it in place, a category change, Quick Edit without changes and Bulk edit all left the date in March, and so did the sitemap. Changing the text still moved it. A typo fix is a text change, so it moves the date as well. The same goes for a new featured image or web address: the date stays.

Be careful if prices, opening times or event dates on your site are kept in separate fields, outside the main text. Changing only those leaves the old date in place, even though visitors see something new. The code runs for every kind of published content, and a shop plugin can also set the date itself. We did not test it with a shop or events plugin.

<h2 id="updated-or-checked">"Last updated" does not mean "checked"</h2>

The date says that somebody pressed a button. It does not say that the prices are right. A page can be updated today and still list last year's fee, and a page from 2023 can be correct in every line.

If readers depend on a fact, say when you checked that fact. Write it in the text, next to the thing itself: "Prices checked on January 2, 2027." Change that line only when you really looked. If nobody will keep it up, leave it out.

To find pages that need a look:

- List your pages from oldest to newest with the free [content inventory tool](/tools/content-inventory), or [sort posts by last edit inside WordPress](/for/wordpress#wordpress-oldest). Treat the order as a hint, because of everything in the table above.
- Search for a value you know has changed, such as an old price, with the free [website text search](/tools/website-text-search). It reads the text of your public pages, so it also finds old text in shared blocks.
- Work through the [content review checklist](/blog/website-content-review-checklist) for the pages that matter most.

Staleaway, our app, covers the remembering. It emails you a few pages from your sitemap on a schedule, and you check them yourself. It picks them at random from the pages you have not reviewed, not by date, and it does not edit your site. It costs $5.99 a month after a 7-day free trial ([see pricing](/pricing)). New accounts are by invitation, so [join the waitlist](/waitlist) if you would like to try it.

<h2 id="method">How we tested</h2>

We used a new WordPress 7.2 site with its default theme, Ipsum 1.0, on January 2, 2027. It ran in WordPress Playground, a temporary copy of WordPress, with no other plugins except in the lock test. A small helper of our own signed in, read the dates and switched the two code examples on and off. We set the dates of the test posts back to March 10, 2026 in the database.

A script then sent WordPress the same kind of requests that the editor, Quick Edit, Bulk edit and the Trash links send, and read both dates afterwards. We tested the changes in the table on posts, and the block and the first code example on a page as well. We changed the custom field with WordPress's own PHP function. We put the block into the template the same way and looked at the finished posts. The menu names come from WordPress 7.2's code and documentation; we did not click through the steps by hand. We did not test older versions, classic themes, page builders or SEO plugins.

<h2 id="questions">Questions</h2>

### Does fixing a typo change the last updated date in WordPress?

Yes. WordPress does not judge how big a change is. In our test, any edit to the text moved the date, and so did changing only the category. Use a plugin that can lock the date if you do not want that.

### Should I show the published date or the last updated date?

Show both if you do update your posts. Google accepts either or both, and asks that each has a clear label such as "Published" or "Last updated" and that the date readers see matches the one in the page's code.

### Will a newer date help my page in Google?

Do not count on it. Google says it uses several signals to estimate when a page was published or significantly updated, and it does not promise to show the date you give. Update the page because something in it changed.

Source for the last two answers: [Google's page on dates in search results](https://developers.google.com/search/docs/appearance/publication-dates), read on January 2, 2027.
