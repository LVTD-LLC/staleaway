# Technology

Staleaway uses Django 5, PostgreSQL, Django Q2/Redis, Django Allauth,
Anymail/Mailgun and a configured MJML HTTP renderer. The frontend is Django templates,
Stimulus, Tailwind and webpack. Production uses the existing CapRover web and worker
services and main-branch GitHub deployment workflows.

## Verification

- `npm ci --include=dev && npm run build`
- `docker compose -f docker-compose-test.yml build`
- `make test` (network-isolated Docker tests; SQLite test database)
- `make test core/tests/test_restoration.py`
- Check current PostgreSQL schema separately when restoring older code; unit tests skip core migrations.

Python requirements are exported from Poetry into requirements.txt for Docker builds.
No dependency/runtime upgrade is part of the restoration.

## Configuration

Use `.env.example`. Keep all credentials server-side. `SITE_URL` is the canonical
origin; `LEGACY_HOSTS` preserves old links. Email sender and Mailgun domain are
configurable. Billing uses the `stripe` package with `STRIPE_SECRET_KEY`, `STRIPE_PRICE_ID`
and `STRIPE_WEBHOOK_SECRET`; without them the app runs and the billing page says checkout
is being set up. `APPRISE_NOTIFY_URL` and `WAITLIST_NOTIFY_EMAIL` route waitlist alerts.
See docs/access-and-billing.md.
Stale content detection calls an OpenAI-compatible chat completions API (OpenRouter by
default) with `requests`; it is off without `STALE_DETECTION_API_KEY`. See docs/stale-detection.md.
Optional analytics/error-reporting integrations should remain optional.

Never rename existing database volumes, media buckets or queue identifiers to match
branding. The Django package is `staleaway`; the database app label stays `core`.
See docs/staleaway-cutover.md and docs/pr8-restoration.md.

Public acquisition analytics use a bounded capture-only PostHog collector; see
`docs/analytics-privacy.md` for exclusions and measurement limits. Run
`npm run test:analytics` for the network-mocked collector checks.
