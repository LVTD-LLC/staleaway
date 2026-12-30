# Acquisition measurement boundary

As of 2026-10-10, browser measurement includes an explicit PostHog `$pageview` on
successful anonymous public pages only: homepage, blog index, technology page,
published articles, and (from 2026-10-15) the free tools hub and content review
planner. From 2026-11-06, the public documentation fit page is also allowlisted, with the
same canonical-only pageview and signup-intent boundaries. From 2026-11-08, the
public WordPress fit page is also allowlisted under those same boundaries; it
does not collect WordPress site addresses, editor URLs or review evidence.
From 2026-11-01, the canonical content inventory comparison page is also
allowlisted. Its pasted lists, membership flags, counts, result rows and exports
never enter analytics; it adds no tool-use event. The optional page-sitemap XML
helper (2026-11-18) also keeps raw XML, extracted URLs, errors and replacement
actions out of analytics; it fetches no child files or external entities. Comparison code makes no
network or storage calls and never reads URL parameters. Planner inputs and outputs stay in the browser; no tool-use events or
values are collected, saved or added to URLs. Account, review, dashboard, sitemap,
authenticated and error pages have no browser analytics configuration. Missing configuration,
blocked storage, DNT/GPC, or a failed request means **unobserved**, not zero traffic.

The collector sends only the canonical public URL/path/host, a new random UUID,
a coarse allowlisted acquisition source, QA/known-bot flags and a measurement
version. Queries, fragments, arbitrary referrer domains, referrer paths, DOM,
form values, document titles, account identifiers and old PostHog cookies are
not sent. The new UUID namespace is intentionally not joined to old email-based
identities. Fetch omits credentials and sends no HTTP referrer.

This uses the official [PostHog capture endpoint](https://posthog.com/docs/api/capture),
rechecked 2026-10-27. It does not load the browser SDK or Plausible outbound-link
script. There is no browser replay, autocapture, pageleave or Web Vitals collection.
Those signals cannot be treated as measured after this boundary change.

## Public signup intent (2026-10-27)

Anonymous public pages also emit `public_signup_cta_clicked` with
`measurement_version = 'public-cta-v1'` for trusted primary-button or keyboard
clicks on the same-origin `/waitlist` link (`/accounts/signup/` before 2026-12-23), including nested icons and
modified primary clicks. It uses the same anonymous UUID and bounded properties
as public pageviews. Only the canonical **source page** is sent: no destination,
link text, placement, DOM attributes, query, fragment or form/tool values.
Links with destination parameters/fragments or credentials are ignored.
There is no listener on private/authenticated/error pages; DNT/GPC and route
configuration are rechecked on each click. Navigation is never blocked or delayed
for analytics, and missing/failed requests remain unobserved.

Filter the production host, exact event/version and exclude `is_qa = true` and
`is_known_bot = true`. Remaining events are not guaranteed human. Counts are
clicks, not signups or unique people; use distinct anonymous IDs for visitor
counts. Same-page pageview/click IDs support public discovery diagnostics, but
are deliberately **not joined to account identities**. A click does not prove
that signup loaded, an account was created, a reminder was accepted, or a human
review happened. Do not call this an organic activation funnel or infer lift.
Browser QA intercepts capture requests; it does not create production accounts
or send reminders. Actual eligible click ingestion remains a separate readback.

## Waitlist request accepted (2026-12-26)

Signup is invite-only, so a waitlist request is the public conversion. After the
server accepts the waitlist form, the confirmation page emits
`public_waitlist_request_accepted` with `measurement_version =
'public-waitlist-v1'` and one fixed `form_placement`: `landing-hero`,
`landing-footer` or `waitlist`. It uses the same anonymous UUID, canonical page
URL, opt-outs and QA/bot flags as public pageviews.

The email, name, website, note, entry ID and any other `source` value are never
sent or rendered into the page. Accepting the form sets a signed, HttpOnly cookie
limited to `/waitlist` for five minutes that holds only the placement. The
next anonymous `/waitlist` page load reads it once and deletes it, and that page
is not stored by the browser, so reloading, bookmarking or sharing
`/waitlist?joined=1` sends nothing. The cookie is not set when analytics is off,
when the honeypot is filled or when the form has errors. Visitors with Do Not
Track or Global Privacy Control still receive the cookie; no event is sent.

A landing form that fails validation is shown again as the full waitlist form,
so a corrected request counts as `waitlist`. `?staleaway_qa=1` does not survive
the form's redirect: for manual QA, intercept the request or add
`&staleaway_qa=1` to the confirmation address before it first loads.

The event means **a form was accepted, not that a new person joined**. It is the
same for a new address, a repeated one and one that already has an account,
because a difference would reveal whether an address is known. The waitlist table
stays the count of real requests. Never copy an anonymous ID into a waitlist
entry or match the two by time.

To see which pages come before a request, take the anonymous IDs that sent this
event and read their earlier `$pageview` events, with `is_qa` and `is_known_bot`
excluded. Visitors who opt out, block storage or change browser are unobserved,
and an earlier page view does not prove that the page caused the request.

## Sitemap finder outcome (2026-12-12)

After a sitemap finder lookup, the anonymous public page emits
`public_tool_result_shown` with `measurement_version = 'public-tool-v1'`,
`tool = 'sitemap_finder'` and one server-rendered `tool_outcome` class:
`found`, `not_found` (every check answered and none held a sitemap),
`incomplete` (a request failed, timed out, redirected, returned an error status
or the budget ran out), `input_error` (the lookup could not start) or `unavailable`
(paused, busy or rate limited). It uses the same anonymous UUID, canonical page
URL, opt-outs and QA/bot flags as public pageviews. The entered domain, sitemap
addresses, per-address results, counts and response details are never rendered
into the analytics block or sent. The browser accepts only the fixed classes on
the finder's canonical path. A result is not a signup or a qualified visitor;
pair it with `public_signup_cta_clicked` on the same anonymous ID only as a
discovery diagnostic, and never join it to account identities. Reloading a
result page re-sends the form, so events count result views, not unique lookups.

From 2026-12-27 a finder result can post a found sitemap address to the content
inventory tool. The address travels in the form body only, never in the page URL
or an event. The inventory tool emits its own outcome class as before, so a finder
result followed by an inventory result on the same anonymous ID suggests, but does
not prove, that the visitor used the button.

## Website text search outcome (2026-12-29)

After a search at `/tools/website-text-search`, the page emits the same
`public_tool_result_shown` event with `tool = 'website_text_search'` and one class:
`found`, `not_found` (every page the sitemap lists was read in full and none
matched), `incomplete` (no match, and some pages were not read), `input_error` or
`unavailable`. The website, the words, matches and page counts are never sent.
Continuing with the next pages is another search and sends its own event. To limit
repeated searches, the server keeps the searched domain and the visitor's network
address in the process's in-memory cache for up to ten minutes.

## Content audit template (2026-12-30)

`/tools/content-audit-template` sends the ordinary anonymous pageview only. Its form
posts to `/tools/content-inventory`, which sends its own outcome class as before,
whether a website or a sitemap address was entered. Downloads of the blank or the
filled workbook are not measured. The filled workbook is built in memory and is part
of the response; neither it nor the page list is stored.

## Server activation measurement (2026-10-12)

The real allauth `user_signed_up` signal queues `user_signed_up` after the database
transaction commits, for password and social account creation. It is not a form
submission, login or email-verification event. The retained custom signup view
has no second measurement hook.

`first_review_reminder_accepted` is eligible only after `email.send()` returns one
accepted message and the existing `EmailSent` record is saved. The task verifies
that this is the account's earliest recorded send, including pre-rollout history.
A zero return or provider exception creates neither a send record nor an event.
This is **email-backend acceptance, not inbox delivery, an open, or a completed
human review**. Existing historical records are not rewritten or backfilled;
old records may include the previous implementation's unchecked send result.

Both events use `measurement_version = 'activation-v1'`, the same stable keyed
HMAC account identity, fixed non-identifying properties, the original event time,
and a deterministic keyed event UUID. Queue retries therefore reuse the event
identity rather than inventing another milestone. Signup uses account creation
time; the reminder uses the first send record's time. No email, raw profile/send
ID, private page URL, review-link token, cookie, DOM or provider payload is sent.
Only the fixed signup host class is accepted from queued properties; legacy private fields and `source_function` are ignored. Anonymous
public visitors are deliberately not joined to these account identities.

Analytics is optional: missing configuration disables it. Enqueue failures are
logged without payloads and do not fail signup or retry an already accepted email.
The PostHog SDK has bounded transport retries; failed SDK enqueue raises in the
analytics job. There is no durable analytics outbox, so an outage or process loss
can leave outcomes unobserved. A successful queue call is not ingestion proof.
SDK runtime metadata may accompany these events; no request scope is supplied.

`try_create_posthog_alias` remains a no-op for compatibility with queued jobs.
Logfire retains default cookie scrubbing. Historical analytics is not deleted.

Contracts checked against [allauth signals](https://docs.allauth.org/en/latest/account/signals.html)
(installed allauth 64.2.1), [Django email](https://docs.djangoproject.com/en/5.1/topics/email/),
and [PostHog 5.4.0 capture source](https://github.com/PostHog/posthog-python/blob/v5.4.0/posthog/client.py).

## Reading outcomes

- Filter `properties.$host = 'staleaway.com'` and
  `properties.measurement_version = 'public-v1'` for the new population.
- Exclude `is_qa = true` and `is_known_bot = true`; remaining traffic is not
  guaranteed human. Browser tests can also use `?staleaway_qa=1`.
- Treat the rollout as a measurement discontinuity. Do not compare old SDK
  autocapture/replay/session counts to the new pageview-only population.
- Read server outcomes separately with the same production host and
  `measurement_version = 'activation-v1'`. Count distinct pseudonymous accounts;
  cohort signups on or after deployment and pair their later first-reminder events.
  Use an explicit observation window and allow for each user's chosen cadence.
  Do not divide all reminders by unrelated signups or combine this with the old
  `public-v1` or `public-cta-v1` population. Compare only mature cohorts.
- Server `$host` identifies the configured deployment, not the signup request.
  On new signups, `signup_host_class` identifies the completion host as
  `canonical`, `legacy`, or `unknown`; absent on historical events means
  unmeasured. No hostname or URL from the request is stored. The completion
  host does not reveal the original landing page or acquisition channel.
- This does **not** join anonymous visits to account signups or attribute activation
  to organic search, an article or an AI referrer. A real production event readback
  is still needed before declaring live coverage. Do not create customer signups
  or send test email merely to manufacture an analytics observation.
- No server event identifies QA or known bots yet. Report that limitation for
  account cohorts; browser QA/bot flags apply only to public pageviews. A successful
  signup is not proof of a human, a verified email address or a qualified user.
- The review-reminder worker keeps send counts and failure types without adding
  account addresses, recipient lists, or provider exception text to its send
  diagnostics or failure results. This does not cover other application logs
  or remove historical records.

## Verification

`npm run test:analytics` exercises collector privacy, stable IDs, malformed legacy
storage, known-referrer boundaries, QA flags, opt-outs and failed requests with
mocked network. Docker-backed `make test` covers rendered route exclusions,
published-only articles, legacy queued jobs, the real signup route, transaction
rollback, first-send ownership, backend rejection, analytics outages and retry
identities. All test email/provider/analytics calls are mocked or local-only.
Inspect actual browser requests after deployment using synthetic markers only.
