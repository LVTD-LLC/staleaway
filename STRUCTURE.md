# Structure

- `staleaway/`: Django settings, routing, canonical-host middleware, storage/logging helpers.
- `core/models.py`: profiles, sitemaps, pages, email preferences, feedback and blog models.
- `core/migrations/`: complete historical schema; retained unchanged during restoration.
- `core/views.py`, `forms.py`: PR #8 dashboard, settings, page review; waitlist, invitation, pricing and billing views.
- `core/waitlist.py`, `core/adapters.py`: invite-only signup (requests, invitation email, allauth gate).
- `core/billing.py`: Stripe customer, Checkout, customer portal and webhook handling for the Pro plan.
- `core/tasks.py`, `utils.py`: sitemap parsing, review email selection and scheduling.
- `core/api/`: session-authenticated UI helpers, the original admin blog endpoint, and `v1.py`, the public REST API.
- `core/services.py`: the single registry of account actions used by the REST API and MCP.
- `core/mcp.py`: stateless MCP Streamable HTTP endpoint over the same registry.
- `core/features.py`: who can use features that are not released to every account.
- `core/freshness.py`, `core/freshness_llm.py`: stale content detection (scan steps, grounding checks, findings) and its two model calls. Staff preview; see `docs/stale-detection.md`.
- `content/blog/`: reviewed Markdown and digest-checked publication manifests; deployment contract in `docs/blog-publishing.md`.
- `core/tests/`: baseline behavior plus restoration, branding and compatibility regression tests.
- `frontend/templates/`: landing, app, account and email templates.
- `frontend/src/`: Stimulus controllers and shared `sa-*` styles.
- `frontend/vendors/`: original Staleaway mark and self-hosted licensed font.
- `deployment/`, `.github/workflows/`: existing web/worker builds and deploy entrypoints.
- `docs/pr8-restoration.md`: approved baseline, exact exceptions and rollback.

Additive model metadata from the later agent/agency versions remains dormant to
preserve data. The corresponding API/domain modules are intentionally removed.
