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
- OAuth-issued access tokens use the same header and are described below.

## OAuth for MCP clients (`core/oauth.py`)

MCP clients that support authorization need only the server URL.

1. An unauthenticated `POST /mcp/` returns 401 with `WWW-Authenticate: Bearer resource_metadata=...`.
2. `/.well-known/oauth-protected-resource` names this site as the authorization server;
   `/.well-known/oauth-authorization-server` lists the endpoints.
3. The client registers itself at `/oauth/register` (public clients only, no secret). Redirect
   URIs must be https, http on loopback, or an application scheme; registration is rate-limited per address.
4. `/oauth/authorize` requires sign-in, shows a consent screen and requires PKCE S256. A bad
   client or redirect URI is shown as an error page and never redirected.
5. `/oauth/token` exchanges the code (single use, 5 minutes, bound to client, redirect URI and
   verifier) for a one-hour access token and a 60-day refresh token.

Access tokens are `ApiToken` rows with `expires_at` and an `oauth_grant`, so `/mcp/` and
`/api/v1/` treat them like personal tokens. Refresh tokens rotate on every use. A replayed
authorization code or refresh token revokes the whole grant. People disconnect apps in
Settings; clients can call `/oauth/revoke`. Codes and refresh tokens are stored as hashes.

Verified end to end with the official Python SDK's `OAuthClientProvider`.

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
- Cleanup of unused registered clients and expired codes.
