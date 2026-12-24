# Product

Staleaway is a website maintenance reminder app for humans.

The core workflow is sitemap import → scheduled email → review link → reviewed page.
Users can set daily/weekly/monthly cadence, pages per email, timezone, preferred time,
and additional email recipients. The dashboard lists sitemaps and their pages.
Access (December 2026): signup is closed. Visitors join the waitlist at /waitlist;
Rasul is notified by email and Apprise, replies personally and sends an invitation link.
Accepting it creates the account and starts a 7-day trial with no card. After the trial
the account needs Pro ($5.99 a month, Stripe Checkout) to add sitemaps, open the dashboard
and receive review emails. Settings, billing and saved review links stay available.
Accounts that existed at launch are founding accounts with permanent Pro.
`Profile.has_access` is the only access rule; historical `state` values never restrict access.

The October 2026 restoration removes later agent APIs, agency tiers and client grouping.
Database metadata from those versions is preserved but not exposed as active product behavior.
See docs/pr8-restoration.md for the exact baseline and compatibility exceptions.

API and MCP (December 2026): every account action is available at `/api/v1/` and through the
MCP server at `/mcp/`, authenticated with tokens created in Settings. Agents can list pages
that need review, mark them reviewed after a real check, and manage sitemaps, schedules and
recipients. Billing actions return Stripe links for a person to open. See docs/api-and-mcp.md.

Stale content detection (December 2026, staff preview): staff accounts get a Findings page.
Staleaway reads a sitemap's pages, lists statements that contradict each other or mention
dates that have passed, and shows the original words, the evidence and a suggested
replacement to approve or dismiss. It never edits a website. Other accounts see no trace of
it until `STALE_DETECTION_AUDIENCE=all`. See docs/stale-detection.md.
