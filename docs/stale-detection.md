# Stale content detection (staff preview)

Staleaway reads the pages of a sitemap and points out statements that look out of date.
Each finding has the exact words on the page, the evidence, a suggested replacement and
Approve / Dismiss. Staleaway never edits a website.

Status, December 2026: built, visible to staff accounts only.

## Who can see it

One rule, `core.features.stale_detection_enabled(profile)`:

- staff or superuser accounts: always;
- everyone else: only when `STALE_DETECTION_AUDIENCE=all` and the account has access
  (trial, subscription or founding account).

That rule gates the Findings page and its actions (404 otherwise), the navigation link,
the six API/MCP actions (`PREVIEW_TOOLS` in `core/services.py`: 404 over REST, absent from
`tools/list`, "Unknown tool" on call), the daily scheduler and the findings email. The
public OpenAPI document and `/docs/api` list released actions only.

### Releasing it to everyone

1. Set `STALE_DETECTION_AUDIENCE=all` on the web and worker apps.
2. Move the six tools from `PREVIEW_TOOLS` into `TOOLS` (drop `feature=`) so they appear in
   the OpenAPI document and public docs, and update the tool count in `test_api_mcp.py`.
3. Mention findings in `components/agent_prompt_text.txt`, PRODUCT.md and the landing page.
4. Check model spend: every account's sitemaps will be scanned weekly.

## What a scan does (`core/freshness.py`)

The queue stops tasks after 90 seconds, so a scan is a chain of short steps
(`core.tasks.run_freshness_scan_step`). Each step claims the next step number, so a
redelivered task does nothing.

1. **Read pages**, five at a time, up to `STALE_DETECTION_MAX_PAGES` (pages never read
   first, then the ones read longest ago). Pages are fetched with the sitemap finder's
   pinned fetch: HTTPS only, public addresses only, redirects only within the same site.
   A page whose text is unchanged since the last scan is not sent to the model again
   (`PageFacts.content_hash`).
2. **Extract** (`freshness_llm.extract_page`): the model lists checkable statements
   (prices, contact details, names, limits, versions, dates) and statements whose own date
   has passed.
3. **Compare** (`freshness_llm.compare_facts`): all stored statements of the sitemap go to
   the model in one batch (400 per batch on large sites), which names pairs that contradict
   and which side is probably out of date.
4. **Record** findings, mark earlier open or approved findings fixed when their original
   words are no longer on the page, finish. A scheduled scan with new findings sends one
   email (`emails/findings.html`) to the account's review recipients.

Two kinds of finding exist today: `contradiction` (two pages disagree) and `expired` (the
page's own date has passed). Both are internal checks. Checking claims against outside
sources is not built.

## Why a finding can be trusted (and when it cannot)

The model's output is never stored as is:

- a statement is kept only if its quote is found on the page (case, spacing and
  typographic quotes folded);
- a passed date must parse and lie before today;
- a contradiction must point at two stored statements with different values on different
  pages, with confidence of at least 0.7;
- a suggested rewrite is dropped when the right value is a literal string on the evidence
  page and the rewrite does not contain it;
- page text is passed as data with an instruction not to follow it, and all output is
  escaped in the page and the email.

What can still go wrong: the model can misjudge whether two statements are about the same
thing, or pick the wrong side as outdated. That is why every finding shows both quotes and
waits for a person. Dismissed findings are never raised again (fingerprint per page).
A finding is not closed automatically when the *other* page is the one that gets corrected;
dismiss it or mark it fixed.

## Decisions

`open` → `approved` (agreed, not fixed yet) → `fixed` (marked by a person or agent, or
detected by a later scan). `open` → `dismissed`. Any of them can be reopened.

Agents: `list_findings`, `get_finding`, `decide_finding`, `mark_finding_fixed`,
`start_freshness_scan`, `get_freshness_scan`. The intended loop is: read approved findings,
make the correction as a change a person reviews, call `mark_finding_fixed` once it is live.

## Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `STALE_DETECTION_AUDIENCE` | `staff` | `staff` or `all` |
| `STALE_DETECTION_API_KEY` | empty | Key for the model endpoint. Empty: no scans run |
| `STALE_DETECTION_API_BASE` | `https://openrouter.ai/api/v1` | Any OpenAI-compatible chat completions API |
| `STALE_DETECTION_MODEL` | `anthropic/claude-haiku-5.5` | Must support JSON schema output |
| `STALE_DETECTION_MAX_PAGES` | `150` | Pages read per scan |
| `STALE_DETECTION_RESCAN_DAYS` | `7` | Days between scheduled scans of a sitemap |

Both the web app and the workers need the same values. The scheduler
(`core.tasks.schedule_freshness_scans`, django-q schedule "Freshness Scans", daily, created
by migration 0024) starts at most five scans per run.

Page text of scanned sites is sent to the model provider. While the feature is a staff
preview that is only the staff account's own sitemaps.

Measured on 2026-12-24 with the default model: 20 pages of staleaway.com took about one
minute; a seven-page test site with three planted contradictions and two ended offers
returned exactly those five findings and none for the decoys (yearly price, a competitor's
price, a historical price, a separate sales address).
