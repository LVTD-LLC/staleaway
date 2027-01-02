# 2027-01-02 — Guide: the WordPress last updated date

- New guide at /blog/wordpress-last-updated-date: show the date with WordPress's own Modified Date block or a short piece of code, and keep it when an edit is small.
- It includes a WordPress 7.2 test of 12 kinds of change. Changing a category, pressing Update in Quick Edit or restoring from the Trash moves the date. Changing a block shared by several pages does not, although visitors see new text.
- The sitemap dates guide and the WordPress page link to it.

## 2027-01-01 — Copyright year

- Show the current year automatically in account email footers.

# 2027-01-01 — Copyright year guide: what changed at New Year

- /blog/website-copyright-year now compares the same home pages on December 24 and January 1. Of 695 pages that said 2026 and could be compared, 492 (71%) already said 2027 shortly after 08:00 UTC on New Year's Day. On 47 pages the year depends on the visitor's clock.
- New section on why a footer still shows last year, in the order to check it: a stored copy, a typed year, a static build, the time zone. The examples now use 2027.
- The code to update the year comes before the study, so readers reach it sooner. New description.
- Inline code in all guides has a light background, like on the tool pages, and no longer shows literal backticks around it.

# 2026-12-31 — Guide: how to find all PDFs on a website

- New guide at /blog/find-all-pdfs-on-a-website: Google search, the website's file library, a crawl, and one line for a single page, with a table of what each method finds and misses.
- It includes a script we tested on a small website with 12 PDFs, a WordPress 7.2 test that shows old versions of a file stay online, and a check of 549 websites on .org, .edu, .gov and similar addresses. Of 246 that link to their own PDFs and have a sitemap we could read in full, 16 list any PDF in it.
- The content review checklist and the website text search link to it.

# 2026-12-31 — Guide: how to remove an old web page

- New guide at /blog/remove-old-web-page: when to use a redirect, a 404 or a 410, what to check before and after, and how to get a page out of Google.
- It includes two original checks. We removed and renamed pages in a new WordPress 7.2 site and recorded what each old address did. We also asked 269 websites for a page that never existed: 91% answered 404, and about one in eleven gave an answer that hides the problem.
- The outdated-content guide, the content review checklist and the content audit template link to it.

# 2026-12-30 — Content audit template for Excel, with your pages already listed

- New page at /tools/content-audit-template: enter a website to get an Excel workbook with its pages already in it, or download it blank. Eleven columns cover the owner, whether the facts are right, the decision, where visitors of a merged or removed page should go, and when to check the page again. It has dropdown lists, a Summary tab and an Example tab with five real rows from our own site.
- The page compares it with seven other free templates that we downloaded and opened on December 30.
- The content inventory tool accepts a website as well as a sitemap address, and offers the filled workbook next to the CSV. If the site has other sitemaps, the result lists them.
- The homepage, the tools page, the content inventory tool and the outdated-content guide link to the template.
- New dependency: XlsxWriter (BSD-2-Clause, no dependencies of its own). `scripts/build_audit_template.py` writes the blank file, and a test fails if the file and the code no longer match.

# 2026-12-29 — Free tool: search a whole website for old wording

- New tool at /tools/website-text-search: enter a website and up to 10 words or phrases, such as an old price or a former product name, and see which pages still contain them, with the words around each match and a CSV. It reads the pages listed in the sitemap, 50 at a time, and a button continues with the next ones.
- It follows robots.txt, opens at most four pages at once, stops when a site keeps refusing requests and limits how often one website or one visitor can search. The result says how many pages were read, so "not found" is never claimed for pages it could not open. Nothing entered is saved.
- The outdated-content guide uses the tool in its search steps and answers how to find pages that no longer match current product messaging. The homepage, the tools page and the content inventory tool link to it.

# 2026-12-28 — The content review checklist has 24 specific checks

- /blog/website-content-review-checklist listed seven broad questions. It now opens with 24 specific checks in seven groups that readers can tick on the page, before any explanation. The free CSV worksheet has the same 24 checks, and a test keeps the two in step.
- The guide shows a real example: the checks run on our own sitemap guide, with what was confirmed, what was wrong and what could not be checked.
- The sitemap guide now says which platform instructions were rechecked on December 28 (WordPress, Yoast, Shopify) and that Webflow's were last checked on October 13.
- Removed an invented example and a repeated privacy note, and shortened the section that repeated the checks. New title and description.

# 2026-12-27 — Free tools show their answer, and the sitemap finder leads to the page list

- The sitemap finder, content inventory and last updated tools reloaded at the top of the page after a lookup, so on a phone or a small laptop the answer was out of view. All three now open at the result, or at the error message. This works without JavaScript, and the checked address stays out of the page address.
- The sitemap finder lists each sitemap address once, with a "List its pages" button that opens the content inventory tool for that address. Before, visitors had to copy the address into the other tool themselves. Compressed files and addresses that were not found have no button.
- The finder's introduction is shorter, so the form sits higher on phones. The details it held are further down the page.

# 2026-12-26 — Anonymous measurement of accepted waitlist requests

- The waitlist confirmation page sends one anonymous event, `public_waitlist_request_accepted`, with only the form's position (landing page top, landing page bottom or waitlist page). This shows which public pages visitors read before asking for access. No email, name, website or note is sent, and the event is the same for new and already known addresses.
- A signed cookie that lasts five minutes and is deleted on first use stops reloads and shared links from being counted. Do Not Track and Global Privacy Control are respected as before.
- Details and limits are in `docs/analytics-privacy.md`.

# 2026-12-25 — Guide: how to review your website content with Claude

- New guide at /blog/review-website-content-with-claude: a prompt for checking website facts, the same instructions as a Claude Code skill, and the results of 30 test runs on a made-up ten-page site with ten planted mistakes. It explains why pasted text is safer than a link and how to use the Staleaway MCP server without marking unchecked pages as reviewed.
- /docs/api (only while the guide is published) and the outdated-content guide link to it. The `lastmod` date of /docs/api moves to 2026-12-25.
- Code samples in guides have space on the left and right instead of touching the edge of the dark box.

# 2026-12-24 — Guide: should you update your website's copyright year?

- New guide at /blog/website-copyright-year: what the year in a copyright notice means, which year to show, code that updates it automatically (HTML, WordPress, Shopify, Hugo), what to check in January, and an original check of 840 public home pages.
- The `lastmod` guide and the outdated-content guide link to it where they mention copyright-year edits.

# 2026-12-24 — Stale content detection (staff preview)

- New Findings page, visible to staff accounts only. Staleaway reads the pages of a sitemap and lists statements that look out of date: pages that contradict each other (two prices for the same plan, two support addresses, different trial lengths) and offers or events whose own date has passed.
- Each finding shows the exact words on the page, the evidence from the other page, a suggested replacement, and Approve, Dismiss, Mark fixed and Reopen. Staleaway never changes a website. A dismissed finding is not raised again, and a later scan marks a finding fixed once the old wording is gone.
- Scans run from the Findings page, through six new API and MCP actions, and once a week per sitemap. A weekly scan that finds something new emails the findings to the account's review recipients.
- Nothing changes for other accounts: no navigation link, the pages and API paths answer "not found", the MCP tool list, the OpenAPI document and the public docs are unchanged, and their sitemaps are not scanned or sent to a model.
- A quote is only kept when it is really on the page, passed dates are checked against today, and contradictions need two stored statements with different values on different pages.
- Setup and release steps are in `docs/stale-detection.md`. Scans stay off until `STALE_DETECTION_API_KEY` is set.

# 2026-12-24 — Public pages match invite-only access and pricing

- The five guides and the review planner still said Staleaway was free and linked to the closed signup page. They now say it is paid after a 7-day free trial, link to /pricing, and send readers to /waitlist, where the public call-to-action click is measured.
- The nonprofit, documentation and WordPress pages told search engines the app costs $0. Their structured data now gives the real monthly price, taken from the same setting as the pricing page, and all three pages link to /pricing.
- /pricing, /waitlist and /docs/api have share titles, descriptions and the share image.
- The `lastmod` guide and the outdated-content guide link to the free last updated checker where they ask readers to check single pages.
- A new test reads every page in the sitemap and fails if one calls the app or an account free, or links to the closed signup page.
- Updated dates and sitemap `lastmod` for the planner and the three audience pages move to 2026-12-24.

# 2026-12-23 — "Give your AI agent access" copy-prompt card

- New card with a Copy prompt button on the dashboard, in Settings → API and MCP, on /docs/api and on the landing page. The prompt tells an agent how to add the Staleaway MCP server, start the sign-in, fall back to a personal token if it cannot do OAuth, confirm the connection, and what to ask before changing anything.
- The button confirms the copy and, where the browser blocks clipboard access, selects the prompt so it can be copied by keyboard.

# 2026-12-23 — OAuth sign-in for MCP, trial emails and a new review email

- AI apps can now connect to the MCP server with only its URL. The app opens a Staleaway page where the person signs in and chooses Allow access; no token is copied. Connected apps are listed in Settings → API and MCP and can be disconnected there. Personal tokens keep working.
- Under the hood this is OAuth 2.1 with PKCE, dynamic client registration and rotating refresh tokens, following the MCP authorization specification.
- New trial emails from Rasul: one about two days before a trial ends and one after it has ended, each sent once, with the person's review progress and a link to subscribe. Founding and subscribed accounts never get them.
- The review email is redesigned: page title, path, description, anything missing for sharing, and one Review button per page, with links to change the schedule and see progress.

# 2026-12-23 — REST API and MCP server

- Every account action is now available to scripts and AI agents: 18 actions covering sitemaps, pages, review status, schedules, recipients, account settings, billing status and links, and feedback.
- MCP server at `/mcp/` (Streamable HTTP) and REST API at `/api/v1/`, with an OpenAPI document at `/api/v1/openapi.json`. Both run the same code, so they cannot drift apart.
- Tokens are created and revoked in Settings → API and MCP. They are shown once and stored only as a hash.
- After a trial ends, product actions return a clear "subscription required" error while account and billing actions keep working.
- Public guide at /docs/api with setup snippets, linked from the landing page, pricing card and footer. See docs/api-and-mcp.md for how it is built.

# 2026-12-23 — Redesign and new media kit

- New visual system across the landing page, pricing, waitlist, sign-in, account creation, password pages, dashboard, sitemap pages, settings, billing, blog, guides and free tools: warm paper background, ink headlines in self-hosted Bricolage Grotesque, one green action colour and a yellow highlighter for anything that needs a look. `DESIGN.md` records the TastefulKit references and rules.
- Landing page rewritten around the problem ("Somewhere on your site, a page is out of date"), with the waitlist form in the hero and at the end, what a review catches, three setup steps, an example email, what Staleaway does and does not do, pricing and an FAQ.
- Dashboard shows pages tracked, reviewed and still to review, with a progress bar per sitemap and a clearer first-run state. Settings has section navigation. Billing shows plan status as a badge.
- New mark, SVG and PNG favicons, Apple touch icon, a 1200x630 share image used by every page, and X header and square social images. See `docs/media-kit.md`. Share images no longer depend on a third-party image service.
- Emails use the new colours.

# 2026-12-23 — Invite-only access, 7-day trial and Staleaway Pro

- Signup is closed. Visitors ask for access at /waitlist; each request is emailed to rasul@staleaway.com with Reply-To set to the applicant and, when configured, posted through Apprise.
- Invitations are sent from the admin panel or Django admin. The link in the email is the only way to create an account, including with GitHub, and works once.
- New accounts get a 7-day free trial with no card. After it, Staleaway Pro is $5.99 a month through Stripe Checkout, with the Stripe customer portal for cards, invoices and cancellation. Subscribing early does not shorten the trial.
- Every account that existed before this release is a founding account and keeps Pro at no charge, permanently.
- When a trial ends without a subscription, the dashboard redirects to /billing and review emails pause. Sitemaps, settings and saved review links are kept.
- New pages: /pricing, /waitlist, /billing. Public pages now say "Join the waitlist" and no longer describe the product as free. The free tools stay free.
- Adds the `stripe` package. See docs/access-and-billing.md for the rules and required environment variables.

# 2026-12-23 — Free website last updated checker

- New tool at /tools/last-updated-checker: enter a public page address to see every date the site gives for it (structured data, meta tags, visible English "Updated" text, sitemap `lastmod` and the `Last-Modified` header), with the most direct usable date first.
- It marks dates as doubtful when at least 90% of a sitemap's dated pages share one day, when the server header was written within ten minutes of the check, or when the date is in the future, and says so when the site's dates disagree by more than a week.
- It shares the sitemap finder's public-address checks, rate limits, single lookup slot, kill switch and Sentry scrubbing. The address is not saved, logged or sent to analytics; only a fixed outcome class is measured.
- Linked from /tools, the sitemap finder and the content inventory tool; their updated dates and sitemap `lastmod` move to 2026-12-23.

# 2026-12-22 — Guide: can you trust sitemap lastmod dates?

- New guide at /blog/sitemap-lastmod: what `lastmod` means, valid date formats, an original check of 342 public website sitemaps, a five-minute test for your own sitemap (one spreadsheet formula or one command), why the dates go wrong on common platforms, and how Google and Bing say they use them.
- The content inventory tool links to the guide next to its dates and in its CSV steps while the guide is published; its updated date and sitemap `lastmod` move to 2026-12-22.
- The outdated-content guide links to the new guide where it warns about `lastmod` dates.

# 2026-12-22 — Find the oldest WordPress content on the WordPress page

- /for/wordpress now shows how to list published posts and pages by last edit: two admin addresses that sort the Posts and Pages screens, the free content inventory tool for a list from the public sitemap, and a WP-CLI export.
- It explains why the Date column looks out of order (it shows the publication date), that WordPress's own sitemap has included last-modified dates since version 6.5, and that Staleaway's reminders pick pages at random rather than by age.
- The content inventory tool's result now says reminders pick unreviewed pages at random, instead of implying the oldest pages come first.
- A matching question joins the WordPress page's FAQ and its structured data; the updated date and sitemap `lastmod` move to 2026-12-22.

# 2026-12-21 — Link the homepage to the content inventory tool and outdated-content guide

- The homepage's review-workload section now points readers without a page list to the free content inventory tool, which builds an oldest-first page list and CSV from a public sitemap.
- A new homepage section introduces the guide to finding outdated website content (sitemap dates, searching for changed facts, visitor questions, keep/update/redirect/remove) and appears only while the guide is published.
- The homepage sitemap `lastmod` moves to 2026-12-21.

# 2026-12-20 — Point the comparison tool to the content inventory tool

- The content inventory comparison tool now tells readers without a page list that the free content inventory tool builds one from a public sitemap, and explains how to copy that tool's CSV `url` column into the selected sitemap list. The XML helper stays for readers who already have one page sitemap's source.
- The comparison page's visible and structured-data updated date and sitemap `lastmod` move to 2026-12-20.

# 2026-12-18 — Link the outdated-content guide from related pages

- The website content review checklist's page-priority section, the content review vs change monitoring FAQ on unchanged pages, and the documentation use case's renamed-control scenario now point to /blog/find-outdated-website-content and its changed-fact search for old values.
- The documentation page link appears only while the guide is published; its visible and structured-data updated date and sitemap `lastmod` move to 2026-12-18.

# 2026-12-17 — Account protection

- Require Cloudflare Turnstile before password signup and sign-in, including direct submissions to legacy hosts.

# 2026-12-17 — Guide: how to find outdated content on your website

- New guide at /blog/find-outdated-website-content: warning signs of an out-of-date page, five ways to find candidates (a page list sorted by sitemap `lastmod` date, `site:` searches for past years and time-bound words, searching for facts you know have changed, a Search Console period comparison, and questions from whoever answers visitors), what each method finds and misses, a keep/update/redirect/remove triage with a fictional example, and how to keep pages from going stale again.
- Cites Google's guidance that `lastmod` is used only when consistently accurate and that `site:` results are not exhaustive; FAQ answers match the visible text and the FAQPage structured data.
- The content inventory tool's "What to do with the CSV" steps link to the guide while it is published.

# 2026-12-16 — Support R2 for blog media

- Separate public image URLs from the R2 upload endpoint for web and workers. Preserve local storage and the existing production bucket name.

# 2026-12-16 — Answer "What is my sitemap URL?" on the sitemap finder

- The sitemap finder page opens its guidance with a short answer to "What is my sitemap URL?": the most common `/sitemap.xml` address, WordPress and Yoast defaults, and why a robots.txt `Sitemap:` line is the address to trust.
- It adds where site managers can see the address (CMS or SEO plugin settings, and Search Console's Sitemaps report, which lists only sitemaps submitted there) and that the Sitemaps protocol allows a sitemap in a folder, which the finder reports only when robots.txt declares it.
- The page title and description now name the sitemap URL question; the finder itself is unchanged.

# 2026-12-15 — More ways to find a sitemap in the sitemap guide

- The sitemap guide has a new "Other ways to find a sitemap address" section: other common filenames (and why a robots.txt `Sitemap:` line beats guessing), a Google `site:` + `filetype:xml` search with its limits, and Search Console's Sitemaps report, which only lists sitemaps submitted through it or its API.
- It now says which steps work on a website you don't manage, and adds a matching question to the guide's FAQ and its structured data.

# 2026-12-14 — Point guide readers to the content inventory tool

- The sitemap guide now offers the free content inventory tool as the quickest way to turn a selected sitemap address into a page list with stated last-modified dates, before the existing XML-copy helper for readers who only have XML source.
- The content review checklist mentions the tool where readers choose which pages to review first, and says the sitemap date is a starting signal rather than a priority.

# 2026-12-13 — Build a content inventory from a sitemap

- New free content inventory tool at /tools/content-inventory: enter a public XML sitemap address to list every page URL it publishes with the stated last-modified date, oldest first, and download it as a CSV with owner, review action and notes columns.
- Sitemap indexes open up to 10 child sitemaps on the same domain; nested indexes, compressed files, other-domain children, files over 5 MB and lists over 2,000 pages are reported as incomplete rather than silently dropped.
- Sitemaps are streamed rather than loaded whole; future last-modified dates and page addresses over 1,000 characters are not trusted, and very large sitemap indexes are marked incomplete.
- Uses the sitemap finder's HTTPS-only pinned-address fetch, rate limits, one-lookup-per-process slot and `SITEMAP_FINDER_ENABLED` kill switch. Document type declarations and non-UTF-8 files are refused before XML parsing, and CSV cells that look like spreadsheet formulas are neutralized.
- The sitemap address and page list are not saved or sent to analytics or Sentry; anonymous analytics records only the outcome class.
- Linked from the free tools page and the sitemap finder's next steps.

# 2026-12-12 — Measure sitemap finder results without the domain

- Anonymous analytics on the sitemap finder records only the result class of a lookup (found, none found, incomplete, could not start, unavailable) so tool use and the follow-on signup click can be counted. The entered domain, sitemap addresses and per-address results are never sent; DNT/GPC and the existing public-page boundary still apply.
- The finder's privacy section says what analytics records.

# 2026-12-11 — Check a sitemap from the sitemap guide

- The sitemap guide points readers to the free sitemap finder before the manual steps, so they can check a public domain in one step and continue with the guide if it finds nothing.

# 2026-12-10 — Read sitemap finder results

- The sitemap finder explains each result (page sitemap, sitemap index, redirect, non-sitemap response, unchecked) and the next steps after finding a sitemap, including choosing a child sitemap and comparing it with your own page list.

# 2026-12-09 — Find a website's sitemap

- New free sitemap finder at /tools/sitemap-finder: enter a public domain to see robots.txt Sitemap lines and whether /sitemap.xml, /sitemap_index.xml or /wp-sitemap.xml holds a page list or sitemap index.
- Lookups are HTTPS-only, pinned to checked public addresses, never follow redirects to other sites, read only a few kilobytes, are rate limited and do not store or send the entered domain to analytics.
- Linked from the free tools page and the site footer.
- Operators can pause outbound lookups with `SITEMAP_FINDER_ENABLED=False`; the page stays available. Each server process runs one lookup at a time, DNS counts toward the 12-second budget, and a response cut off by the deadline shows as unchecked.
- Sentry no longer sends trace headers to other sites and drops sitemap finder traces, form data and local variables.

# 2026-12-08 — Compare built-in documentation review reminders

- The documentation review page summarizes how Document360, Notion, Guru and Zendesk Knowledge describe review owners, due reviews and verification records, with plan notes and Staleaway's limits beside them.

# 2026-12-07 — Download the content review checklist as a worksheet

- The website content review checklist offers a free CSV worksheet and explains which checks wait until a draft is published.
- Keep the checklist reference with the checklist rather than under the draft-review section, and clarify how to name worksheet copies.

# 2026-12-05 — Find the imported URLs for an inventory comparison

- Identify the dashboard column that lists imported pages, including pages that do not need review.

# 2026-12-04 — Prepare the intended inventory from a spreadsheet

- Show editors which cells to copy before comparing their review scope with a sitemap.

# 2026-12-03 — Open the sitemap XML instructions directly

- The sitemap guide now links into the XML helper so readers see its instructions before pasting public sitemap XML.

# 2026-12-01 — Distinguish signup completion hosts

- Label new signup outcomes as canonical, legacy or unknown without recording request URLs or changing signup behavior.

# 2026-11-27 — Choose between storefront sitemaps

- Show editors how to tell a storefront catalog from a same-language blog before importing pages for review.

# 2026-11-25 — Compare review scope before importing

- Add a two-list worksheet example to the sitemap guide. Readers can extract public page URLs before signup without treating an untested import as empty or complete.

# 2026-11-24 — Retired pages in reminder lists

- Show inventory comparison readers how to exclude a retired page from reminders without deleting its saved record.

# 2026-11-23 — Avoid overlapping review lists

- Explain when an existing sitemap index already covers a child sitemap, before a returning user adds another review list.

# 2026-11-22 — Choose sitemap entries for translated pages

- Explain how to check that both language versions are included in a sitemap review.

# 2026-11-21 — Protect first-sitemap setup diagnostics

- Keep the submitted sitemap URL, account email, nested sitemap addresses and raw fetch errors out of dashboard-save and initial and recurring import diagnostics. The importer and reminder workflow are unchanged.

# 2026-11-20 — Minimize reminder worker diagnostics

- Keep aggregate reminder counts and exception types in worker diagnostics without logging account email addresses, recipient lists, or raw provider errors. Delivery, scheduling, and activation-event behavior are unchanged.

# 2026-11-19 — Prepare the selected sitemap list from the guide

- Show sitemap-guide readers how to turn a public page sitemap into the selected list in the existing comparison tool, without mistaking an index or the comparison for an import.
- Preserve the original publication date, title, URL, tool behavior, analytics and reminder workflow.

# 2026-11-18

- Add an optional browser-only page-sitemap XML helper to the existing content inventory comparison: bounded, all-or-nothing extraction, explicit list replacement, index guidance and no fetch, storage or account changes.

# 2026-11-10 — WordPress review choice from the sitemap guide

- Link the sitemap guide's WordPress section to the existing reminder-fit guide, including the choice between an external email habit and native owners, dates and review records.
- Preserve the article's title, description and original publication date, the WordPress page's content date, and all reminder, analytics and free-access behavior. Publish through the guarded content-manifest transition.

# 2026-11-08 — WordPress public-page review reminder fit

- Add a source-backed WordPress fit page distinguishing external public-page reminders from native ownership, deadlines and review records.
- Show a fictional public-permalink → authorized WordPress correction → logged-out live verification path, extending the existing review log rather than adding a second tracker.
- Link the page from the homepage and tools hub; include content dates, schema and canonical-only anonymous measurement while preserving private boundaries, reminder behavior and free access.

# 2026-11-07 — Documentation example from the workflow guide

- Link the review-versus-monitoring guide's existing decision record to the public documentation version-and-task example, so readers can record checks for supported versions without starting a second log.
- Preserve the article's title, description and original publication date, the documentation page's content date, and all reminder, analytics and free-access behavior. Publish the article update through the existing guarded manifest transition.

# 2026-11-06 — Public documentation review reminder fit

- Add a source-backed documentation fit page with a fictional version-and-evidence card, public-only setup, and explicit release-review, approval and per-page deadline limits.
- Link it from the homepage and tools hub, include its content date in the sitemap, and retain canonical-only anonymous measurement with private-route exclusions.
- Preserve reminder behavior, customer records, free access, existing tool calculations and all earlier content publication dates.

# 2026-11-05 — Choose a review scope before estimating workload

- Link the planner's page-count step to the existing inventory comparison tool. Explain that the chosen review list, not the three-list combined total, supplies the workload count.
- Keep comparison inputs, calculations, exports and analytics unchanged; no automatic count transfer. Update only the planner's actual content date, schema date and sitemap lastmod.

# 2026-11-04 — Clarify who receives review reminders

- Explain the existing enabled-address selection and account-email fallback beside the recipient controls in Settings. Disabling or removing all listed addresses is not a pause control.
- Distinguish recipient setup from inbox delivery and completed review; preserve reminder behavior, private-page analytics exclusions and customer data.

# 2026-11-03 — Reconciliation guide to comparison tool

- Link the sitemap guide's three-list reconciliation step to the existing free content inventory comparison tool, with public-input, exact-match and manual-follow-up boundaries.
- Preserve the guide's original title, description and publication date; use the existing digest-guarded publishing workflow for the content update.

# 2026-11-02 — Carry nonprofit page checks through a volunteer handover

- Extend the existing nonprofit fit page with a source-backed, fictional pending program-hours check, responsible and backup roles, and a manual follow-up that stays open across editor changes.
- Link to the existing review log and first-reminder setup guide; distinguish editorial continuity from account access and separate review lists. Preserve product behavior, original publication, metadata, customer data and free access.

# 2026-11-01 — Compare content inventory with sitemap and import scope

- Add a free browser-only three-list URL comparison with exact membership groups, neutral manual follow-up and a complete local CSV download. Inputs stay out of network requests, storage and analytics; no account or import state changes.
- Publish the tool through the homepage, tools hub and sitemap with explicit limits, a fictional worked example and a manual worksheet. Preserve content-review reminders, free feature access and customer data.
- Extend targeted parsing, route and privacy checks and the existing CI preview/test pipeline.

# 2026-10-31 — Prepare for the first review reminder

- Extend the existing sitemap guide with a first-reminder readiness check: save and recheck the batch, local time and recipients, including the account-email fallback. Distinguish setup, inbox receipt and actual review work with a fictional example.
- Preserve the guide's title, description, original publication and guarded publishing; no reminder logic, analytics, account, pricing or storage changes.

# 2026-10-30 — Take a planned batch into the review log

- Add a contextual, published-only link from the workload planner's calculated result to the existing blank and fictional-example review log. Explain that estimates are not completed reviews and that the optional manual CSVs stay separate from Staleaway.
- Preserve calculations, exports, analytics, reminder behavior and the checklist's publication history. Update only the planner's actual content date, schema date and sitemap lastmod; cover missing, draft and published guide states.

# 2026-10-29 — Choose the next page to review

- Extend the existing content review checklist with a manual page-priority sequence, a clearly fictional backlog example and a section jump link. Distinguish urgent corrections, time-sensitive checks and routine reader tasks.
- Link the method to the existing review log and workload planner; explain that priorities and deadlines remain manual, not Staleaway features. Preserve article metadata, original publication and guarded publishing; no queue, analytics, customer-data or billing changes.

# 2026-10-28 — Tools-to-workflow discovery

- Add a published-only comparison link and concise workflow-fit guidance before the tools hub signup CTA. Keep recurring reminders separate from page-specific deadlines and change detection; preserve free access, private workflows and existing guide content.

# 2026-10-27

- Add bounded anonymous signup-link intent measurement on public resources, with canonical-only source URLs, opt-out/QA boundaries, unchanged navigation and no account-identity join.

# 2026-10-26 — Review dates, expiry and CMS workflow fit

- Extend the existing content-review/change-monitoring comparison with a source-checked review-date versus expiry decision aid and a clearly fictional deadline handoff.
- Explain CMS scheduler limits and when an existing editorial workflow is sufficient; keep page-specific deadlines separate from random review reminders. Preserve the guide’s title, original publication, guarded publishing and free product behavior.

# 2026-10-25 — Downloadable manual content review log

- Add ungated blank and clearly fictional CSV review logs to the existing checklist, with separate review decisions, follow-up status and live-correction evidence. Keep the visible HTML fields as an alternative.
- Add section jump links and concise spreadsheet/privacy guidance. Preserve the guide’s title, original publication and guarded update workflow; no account exports, tracking, reminders, permissions or billing changes.

# 2026-10-23 — Content review reminders for nonprofit editors

- Add a source-checked nonprofit fit page with fictional public-page fact checks, a routine-review/direct-update decision diagram and honest account, deadline and coverage limits.
- Connect the homepage and free tools hub to the new page; add canonical, dated sitemap and structured data. Extend existing anonymous canonical-only pageview measurement while preserving private/authenticated exclusions.
- Render the new page in isolated CI previews and cover discovery, schema and privacy boundaries. No content publisher, review selection, customer storage, billing or team-permission changes.

# 2026-10-22 — Reconcile sitemap inputs with a review inventory

- Extend the existing sitemap guide with a copyable three-list mismatch record and clearly fictional next-action examples. Distinguish intended inventory, selected XML and actual imported pages without implying complete imports, synchronization or private-page support.
- Add section jump links for the longer guide; preserve its title, URL, original publication date and guarded publishing workflow. No importer, reminder, analytics, storage or billing changes.

# 2026-10-21 — Match review plans to the right workflow

- Help workload-planner readers choose between regular human-review reminders, page-specific deadlines and change monitoring before signing up.
- Link the existing comparison only while it is published. Keep calculations, local-only inputs and free access unchanged; update only the planner's content modification date.

# 2026-10-20 — Connect imported pages to reminder setup

- Show each sitemap's saved reminder preferences with a direct link to its settings, and connect imported-page checks to email recipients and timing.
- Explain that an empty page list is not an import success or failure signal; offer a safe recheck without duplicate sitemap entries. Scheduling, review selection and private-page analytics remain unchanged.

# 2026-10-18 — Keep content-review handoffs actionable

- Extend the existing website content review checklist with a copyable owner-handoff record and a clearly fictional follow-through example. Separate accepted work, permission to publish and live-result verification.
- Ground the guidance in published council practices, keep unresolved dates intact and keep private access details out of shared records.
- Preserve the article title, URL and original publication date through the guarded publishing workflow. No new product assignments, review-queue behavior, analytics or billing changes.

# 2026-10-17 — Choose content reviews or change monitoring

- Publish a source-checked comparison with an original change/accuracy decision diagram, clearly fictional examples and a copyable follow-up record. Credit automated rules, AI and technical monitoring without implying Staleaway provides them.
- Add published-only homepage discovery and scoped question structured data; preserve existing checklist, sitemap and workload-planning intent. Cover publication visibility, draft boundaries and rendered question/diagram consistency.
- Keep the guarded publishing path, review selection, customer data, analytics privacy and free access unchanged.

# 2026-10-16 — Connect review guides to the workload planner

- Add contextual planner links at the scheduling step of the review checklist and after sitemap-import guidance, so readers can choose a manageable manual review batch without creating an account.
- Keep both guides’ intent, titles, existing review workflow and planner calculations unchanged. Use exact previous-publication digests to preserve editorial safeguards; publication updates modification dates while retaining original publication dates.

# 2026-10-15 — Free content review workload planner

- Add a client-only whole-page review planner and a free tools hub, with homepage, blog and footer discovery. Calculate workload and target capacity without promising app coverage or completion dates.
- Keep planner inputs local: no upload, persistence, URL parameters, tool-use events or customer data. Add accessible validation, plain-text copy/download, reset, and a manual fallback for unavailable JavaScript.
- Add public canonical/schema/sitemap coverage, arithmetic and boundary regression tests, and planner preview artifacts. Preserve free access, existing privacy exclusions, reminder selection, storage and database behavior.

# 2026-10-14 — Sitemap setup help and visible validation

- Link the published sitemap-finding guide beside both sitemap inputs in a new tab without sending a referrer; clarify that saving a URL is not import confirmation.
- Keep invalid submissions visible for returning users and for first-time users who previously skipped onboarding; preserve entered values and associate help/errors with the input.
- Cover published-only help, ownership and validation recovery in isolated tests and render synthetic onboarding previews. No queue, billing, customer-data or analytics changes.

# 2026-10-13 — Find a sitemap and start a focused review list

- Publish a source-checked sitemap-finding guide with CMS starting points, an index-versus-page-list diagram, and a manual import-readiness worksheet. Explain import and reminder limits without indexing or completion promises.
- Add published-only homepage discovery, process/question structured data and publication regression coverage; retain the existing guarded blog publisher. Keep blog list markers inside the mobile column and wrap XML examples legibly.
- Replace the unsupported onboarding promise to process every page in under a minute with background-import guidance. No parser, queue, account, storage or billing behavior changes.

# 2026-10-12 — Measure real activation milestones safely

- Wire pseudonymous signup measurement to the active allauth signal, after commit, including social signups. Keep account and review pages free of browser analytics.
- Measure the first recorded reminder only after email-backend acceptance; a zero send result no longer creates a successful-send record. Preserve existing history, review selection, cadence and all-free access.
- Use fixed analytics properties and stable retry identities; analytics queue failure cannot fail signup or retry an accepted email. Document unobserved delivery, organic attribution and outage limits; add Docker-backed regression coverage.

# 2026-10-11 — Publish a practical content review checklist

- Add a repository-reviewed website content review guide and homepage discovery link, with an organization byline, visible publication date and article/process/breadcrumb structured data.
- Publish approved Markdown into the existing blog during web deployment. Guard against unrelated content, draft collisions and unapproved edits; preserve publication dates on repeat deployments. No database migration, worker, reminder or billing changes.
- Add Docker-backed publication/privacy-boundary checks and public-only preview artifacts for pre-merge visual review.

# 2026-10-10 — Bound acquisition analytics to public pages

- Replace browser SDK/autocapture/replay and duplicate outbound-link tracking with explicit anonymous public pageviews. Keep private/account/error pages out of browser analytics; never send URL queries, fragments, raw referrers or page contents.
- Keep signup outcome events with pseudonymous server IDs and fixed properties; stop cookie/email aliasing, including legacy queued jobs. Restore default cookie scrubbing in diagnostics.
- Add route, collector and queue regression checks. Document the measurement break and unverified activation attribution; preserve customer data, reminder behavior and all free features.

# 2026-10-09 — Preserve homepage hero spacing

- Shorten the SEO-refined hero sentence to preserve its original desktop line count and keep secondary links clear of decorative artwork. Search metadata is unchanged.

# 2026-10-09 — Public SEO foundations

- Add a sitemap-discovering robots.txt and descriptive homepage metadata.
- Link the blog and technology pages from public navigation; use the public layout for technology information and the current contact address. Remove unsupported AI-service descriptions.
- Enforce published-only blog listing/detail views; safely serialize article text in structured data and support posts without images.
- Use the configured site origin for public canonical URLs; add regression coverage and sanitized SEO foundations.

## 2026-10-08 — IndexNow
- Add public ownership proof and revision-verified post-deploy/hourly sitemap notifications with retries and success-only checkpoints.
- Correct public sitemap homepage (exclude login-only dashboard), include only published blog entries, and preserve full modification timestamps.
- Add Docker-backed CI coverage. No database, billing, review queue, or email changes.

# Changelog

## 2026-10-07

- Move the default and production Mailgun sending domain to `mg.staleaway.com`, preserving the Staleaway From address, reply forwarding and suppressions. Document paired domain/key configuration and safe delivery verification.

# 2026-10-04 — Staleaway email sender

- Default transactional and review-reminder emails to `Rasul from Staleaway <rasul@staleaway.com>`, using the dedicated Mailgun domain. Environment overrides remain supported.
- Existing accounts use the same global sender; no account or preference migration is required.

# Free access — 2026-10-04

- Make every feature free, with no pricing page, checkout, subscription controls or payment-status messaging.
- Remove Stripe SDK, webhook handling, billing settings, API/controller and local CLI service.
- Replace the admin billing metric with users who have sitemaps; retain all existing data and schema history.
- Verify sitemap import, scheduling settings, recipients and page reviews across all historical account states.

# 2026-10-04 — PR #8 restoration and Firefox-inspired design

- Restore the PR #8 sitemap/email review product and monthly/yearly billing; remove later agent/agency workflows.
- Use Staleaway branding with a purple, condensed-type, rounded-card visual system inspired by the supplied Firefox reference.
- Preserve existing users, additive database fields/migrations, media, queue and Staleaway hosting/email compatibility.

<!-- Types of changes -->
**Added** for new features.
**Changed** for changes in existing functionality.
**Deprecated** for soon-to-be removed features.
**Removed** for now removed features.
**Fixed** for any bug fixes.
**Security** in case of vulnerabilities.

# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2026-10-04]
### Changed
- Rebranded PageFresh / Cleanapp to Staleaway at https://staleaway.com across UI, email, API documentation, Python package, and deployment configuration.
- Made media bucket, queue name, and analytics site explicit environment settings so existing data and queued work survive the rename. Legacy billing-limit environment names remain supported.
- Added a data-preserving cutover and rollback runbook.

## [Unreleased]
### Added
- `Skip onboarding` option

### Changed
- Default PageFresh sender email now resolves from `DEFAULT_FROM_EMAIL` with a
  `rasul@lvtd.dev` fallback.

### Removed
- djstripe
# 2026-11-17 — Signup readiness and accessible account fields

- Explain the sitemap-to-reminder setup after account creation, with existing published sitemap help and workflow help opening separately so entered form details remain in place.
- Use visible, correctly named signup labels and new-password autocomplete while preserving account validation, redirects, social sign-in and private analytics exclusions.
- Add isolated default/error signup previews and regression checks for published-only help and invalid-form retention. No reminder-selection, billing or customer-data changes.
