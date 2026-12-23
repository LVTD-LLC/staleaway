# API and MCP

Public guide: `/docs/api`. Machine-readable reference: `/api/v1/openapi.json`.

## One registry

`core/services.py` holds `TOOLS`, a tuple of `Tool(name, input schema, handler, method, path, ...)`.

- `core/api/v1.py` builds one REST route per tool and generates the OpenAPI document from it.
- `core/mcp.py` lists the same tools and calls the same handlers.
- `services.run()` validates input, enforces access and calls the handler for both.

To add an action: write the handler and input schema, add a `Tool`, add tests (including one
proving another account's data is unreachable). It then appears in the API, MCP, OpenAPI and
the public docs table. `test_api_mcp.py` fails if the three surfaces disagree.

## Authentication

- Tokens are created in Settings → API and MCP, start with `sa_`, and are shown once.
- Only a SHA-256 hash and a 10-character prefix are stored (`ApiToken`). Revoking sets `revoked_at`.
- Both endpoints accept `Authorization: Bearer <token>` only. Session cookies are ignored, which
  is why the routes are CSRF-exempt.
- A token has full access to its account. There are no scopes yet.

## Access

Tools marked `needs_access` return `402 payment_required` (REST) or an `isError` result (MCP)
when the account's trial has ended without a subscription. Account, billing and feedback tools
stay available so an agent can report the situation and hand a checkout link to a person.

## MCP transport

Streamable HTTP, stateless: each POST carries one JSON-RPC message and gets a JSON response.
No session id, no SSE stream (GET returns 405), no batches. This runs on the existing gunicorn
WSGI workers. A request with an `Origin` header from another site is rejected. Supported
protocol versions are listed in `core/mcp.py`; unknown versions negotiate down to the newest.

Verified with the official Python SDK client (`mcp.client.streamable_http`).

## Not built yet

- Per-token scopes or read-only tokens.
- Rate limits per token.
- OAuth for MCP clients that require it.
