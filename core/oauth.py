"""OAuth 2.1 authorization server for MCP clients.

Implements what the MCP authorization spec asks of a server: protected-resource and
authorization-server metadata, dynamic client registration for public clients, the
authorization-code grant with mandatory PKCE (S256), and rotating refresh tokens.
Access tokens are ordinary ``ApiToken`` rows with an expiry, so ``/mcp/`` and
``/api/v1/`` authenticate them exactly like personal tokens.
"""

import base64
import hashlib
import json
import secrets
from datetime import timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.core.cache import cache
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from core.model_utils import hash_api_token
from core.models import ApiToken, OAuthClient, OAuthCode, OAuthGrant
from staleaway.utils import get_staleaway_logger

logger = get_staleaway_logger(__name__)

CODE_LIFETIME = timedelta(minutes=5)
ACCESS_TOKEN_LIFETIME = timedelta(hours=1)
REFRESH_TOKEN_LIFETIME = timedelta(days=60)
SCOPE = "staleaway"
MAX_REDIRECT_URIS = 10
REGISTRATIONS_PER_HOUR = 30
BLOCKED_SCHEMES = {"javascript", "data", "vbscript", "file", "blob", "about"}
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "[::1]", "::1"}


def issuer() -> str:
    return settings.SITE_URL.rstrip("/")


def resource_urls() -> set[str]:
    base = issuer()
    return {base, base + "/", base + "/mcp", base + "/mcp/"}


def _cors(response):
    # Public metadata and token exchange for public clients; no cookies are involved.
    response["Access-Control-Allow-Origin"] = "*"
    response["Access-Control-Allow-Headers"] = "Content-Type, Authorization, MCP-Protocol-Version"
    response["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return response


def _json(payload: dict, status: int = 200):
    response = JsonResponse(payload, status=status)
    response["Cache-Control"] = "no-store"
    return _cors(response)


def _oauth_error(error: str, description: str, status: int = 400):
    return _json({"error": error, "error_description": description}, status)


# --- discovery ----------------------------------------------------------------------------


@require_http_methods(["GET", "OPTIONS"])
def protected_resource_metadata(request):
    return _cors(
        JsonResponse(
            {
                "resource": issuer() + "/mcp/",
                "authorization_servers": [issuer()],
                "bearer_methods_supported": ["header"],
                "scopes_supported": [SCOPE],
                "resource_name": "Staleaway",
                "resource_documentation": issuer() + "/docs/api",
            }
        )
    )


@require_http_methods(["GET", "OPTIONS"])
def authorization_server_metadata(request):
    base = issuer()
    return _cors(
        JsonResponse(
            {
                "issuer": base,
                "authorization_endpoint": base + "/oauth/authorize",
                "token_endpoint": base + "/oauth/token",
                "registration_endpoint": base + "/oauth/register",
                "revocation_endpoint": base + "/oauth/revoke",
                "response_types_supported": ["code"],
                "grant_types_supported": ["authorization_code", "refresh_token"],
                "code_challenge_methods_supported": ["S256"],
                "token_endpoint_auth_methods_supported": ["none"],
                "revocation_endpoint_auth_methods_supported": ["none"],
                "scopes_supported": [SCOPE],
                "service_documentation": base + "/docs/api",
            }
        )
    )


# --- dynamic client registration ----------------------------------------------------------


def redirect_uri_allowed(uri) -> bool:
    """https anywhere, http only on loopback, or an app's private scheme. No fragments."""
    if not isinstance(uri, str) or not uri or len(uri) > 500 or any(c.isspace() for c in uri):
        return False
    try:
        parts = urlsplit(uri)
    except ValueError:
        return False
    scheme = parts.scheme.lower()
    if not scheme or parts.fragment or scheme in BLOCKED_SCHEMES:
        return False
    if scheme == "https":
        return bool(parts.hostname)
    if scheme == "http":
        return (parts.hostname or "").lower() in LOOPBACK_HOSTS
    return True


def _client_ip(request) -> str:
    forwarded = [
        p.strip() for p in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if p.strip()
    ]
    return forwarded[-1] if forwarded else request.META.get("REMOTE_ADDR", "unknown")


def _registration_allowed(request) -> bool:
    key = f"oauth-register:{_client_ip(request)}"
    cache.add(key, 0, 3600)
    try:
        return cache.incr(key) <= REGISTRATIONS_PER_HOUR
    except ValueError:
        cache.set(key, 1, 3600)
        return True


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def register(request):
    if request.method == "OPTIONS":
        return _cors(HttpResponse(status=204))
    if not _registration_allowed(request):
        return _oauth_error("too_many_requests", "Too many registrations. Try again later.", 429)
    try:
        data = json.loads(request.body[:20000] or b"{}")
    except ValueError:
        data = None
    if not isinstance(data, dict):
        return _oauth_error("invalid_client_metadata", "Body must be a JSON object.")
    uris = data.get("redirect_uris")
    if not isinstance(uris, list) or not 1 <= len(uris) <= MAX_REDIRECT_URIS:
        return _oauth_error("invalid_redirect_uri", "Provide between 1 and 10 redirect_uris.")
    if not all(redirect_uri_allowed(uri) for uri in uris):
        return _oauth_error(
            "invalid_redirect_uri",
            "Redirect URIs must use https, http on localhost, or an application scheme.",
        )
    if data.get("token_endpoint_auth_method", "none") != "none":
        return _oauth_error("invalid_client_metadata", "Only public clients (auth method none).")
    name = data.get("client_name")
    name = name.strip()[:120] if isinstance(name, str) and name.strip() else "MCP client"
    client = OAuthClient.objects.create(name=name, redirect_uris=uris)
    logger.info("OAuth client registered", client_pk=client.pk)
    return _json(
        {
            "client_id": client.client_id,
            "client_id_issued_at": int(client.created_at.timestamp()),
            "client_name": client.name,
            "redirect_uris": client.redirect_uris,
            "token_endpoint_auth_method": "none",
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "scope": SCOPE,
        },
        201,
    )


# --- authorization ------------------------------------------------------------------------


def _redirect_with(uri: str, params: dict):
    parts = urlsplit(uri)
    query = parse_qsl(parts.query, keep_blank_values=True) + [
        (k, v) for k, v in params.items() if v
    ]
    location = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))
    # Not HttpResponseRedirect: native apps register private schemes it would refuse.
    response = HttpResponse(status=302)
    response["Location"] = location
    response["Cache-Control"] = "no-store"
    return response


def _failure(request, message: str):
    """Problems with the client or redirect URI are shown here, never redirected."""
    return render(request, "oauth/error.html", {"message": message}, status=400)


@require_http_methods(["GET", "POST"])
def authorize(request):
    params = request.POST if request.method == "POST" else request.GET
    client = OAuthClient.objects.filter(client_id=params.get("client_id", "")).first()
    if not client:
        return _failure(request, "This application is not registered with Staleaway.")
    redirect_uri = params.get("redirect_uri", "")
    if redirect_uri not in client.redirect_uris:
        return _failure(request, "The application sent a return address it did not register.")
    state = params.get("state", "")

    def reject(error: str, description: str):
        return _redirect_with(
            redirect_uri, {"error": error, "error_description": description, "state": state}
        )

    if params.get("response_type") != "code":
        return reject("unsupported_response_type", "Only the authorization code flow is supported.")
    challenge = params.get("code_challenge", "")
    if params.get("code_challenge_method") != "S256" or not 43 <= len(challenge) <= 128:
        return reject("invalid_request", "PKCE with code_challenge_method=S256 is required.")
    resource = params.get("resource", "")
    if resource and resource not in resource_urls():
        return reject("invalid_target", "Unknown resource.")

    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path(), login_url=settings.LOGIN_URL)

    if request.method == "GET":
        context = {
            "client": client,
            "redirect_host": urlsplit(redirect_uri).netloc or urlsplit(redirect_uri).scheme + "://",
            "fields": {
                "client_id": client.client_id,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "state": state,
                "resource": resource,
                "scope": params.get("scope", ""),
            },
        }
        response = render(request, "oauth/authorize.html", context)
        response["Cache-Control"] = "no-store"
        return response

    if request.POST.get("decision") != "approve":
        return reject("access_denied", "The request was declined.")
    code = secrets.token_urlsafe(32)
    OAuthCode.objects.create(
        code_hash=hash_api_token(code),
        client=client,
        profile=request.user.profile,
        redirect_uri=redirect_uri,
        code_challenge=challenge,
        resource=resource,
        expires_at=timezone.now() + CODE_LIFETIME,
    )
    logger.info("OAuth access approved", client_pk=client.pk, profile_id=request.user.profile.pk)
    return _redirect_with(redirect_uri, {"code": code, "state": state})


# --- tokens -------------------------------------------------------------------------------


def _token_response(grant: OAuthGrant, refresh_token: str):
    _, access_token = ApiToken.issue(
        grant.profile,
        grant.client.name,
        expires_at=timezone.now() + ACCESS_TOKEN_LIFETIME,
        oauth_grant=grant,
    )
    return _json(
        {
            "access_token": access_token,
            "token_type": "Bearer",
            "expires_in": int(ACCESS_TOKEN_LIFETIME.total_seconds()),
            "refresh_token": refresh_token,
            "scope": SCOPE,
        }
    )


def _pkce_matches(verifier: str, challenge: str) -> bool:
    if not 43 <= len(verifier) <= 128:
        return False
    digest = hashlib.sha256(verifier.encode("ascii", "ignore")).digest()
    computed = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    return secrets.compare_digest(computed, challenge)


def _exchange_code(data, client: OAuthClient):
    code = OAuthCode.objects.filter(
        code_hash=hash_api_token(data.get("code", "")), client=client
    ).first()
    if not code:
        return _oauth_error("invalid_grant", "Unknown authorization code.")
    if code.used_at:
        # A code presented twice means it leaked; withdraw what the first use obtained.
        if code.grant and not code.grant.revoked_at:
            code.grant.revoke()
        return _oauth_error("invalid_grant", "Authorization code was already used.")
    if code.expires_at <= timezone.now():
        return _oauth_error("invalid_grant", "Authorization code expired.")
    if data.get("redirect_uri", "") != code.redirect_uri:
        return _oauth_error("invalid_grant", "redirect_uri does not match.")
    if not _pkce_matches(data.get("code_verifier", ""), code.code_challenge):
        return _oauth_error("invalid_grant", "PKCE verification failed.")
    resource = data.get("resource", "")
    if resource and resource not in resource_urls():
        return _oauth_error("invalid_target", "Unknown resource.")
    with transaction.atomic():
        claimed = OAuthCode.objects.filter(pk=code.pk, used_at__isnull=True).update(
            used_at=timezone.now()
        )
        if not claimed:
            return _oauth_error("invalid_grant", "Authorization code was already used.")
        refresh_token = "sar_" + secrets.token_urlsafe(40)
        grant = OAuthGrant.objects.create(
            client=client,
            profile=code.profile,
            refresh_token_hash=hash_api_token(refresh_token),
            resource=code.resource,
            expires_at=timezone.now() + REFRESH_TOKEN_LIFETIME,
        )
        OAuthCode.objects.filter(pk=code.pk).update(grant=grant)
        return _token_response(grant, refresh_token)


def _refresh(data, client: OAuthClient):
    presented = hash_api_token(data.get("refresh_token", ""))
    grant = OAuthGrant.objects.filter(client=client, refresh_token_hash=presented).first()
    if not grant:
        replayed = OAuthGrant.objects.filter(
            client=client, previous_refresh_token_hash=presented, revoked_at__isnull=True
        ).first()
        if replayed:
            replayed.revoke()
            logger.warning("OAuth refresh token replayed; grant revoked", grant_pk=replayed.pk)
        return _oauth_error("invalid_grant", "Unknown refresh token.")
    if grant.revoked_at or grant.expires_at <= timezone.now() or not grant.profile.user.is_active:
        return _oauth_error("invalid_grant", "Refresh token is no longer valid.")
    with transaction.atomic():
        refresh_token = "sar_" + secrets.token_urlsafe(40)
        rotated = OAuthGrant.objects.filter(pk=grant.pk, refresh_token_hash=presented).update(
            previous_refresh_token_hash=presented,
            refresh_token_hash=hash_api_token(refresh_token),
            expires_at=timezone.now() + REFRESH_TOKEN_LIFETIME,
        )
        if not rotated:
            return _oauth_error("invalid_grant", "Refresh token was already used.")
        grant.access_tokens.filter(revoked_at__isnull=True).update(revoked_at=timezone.now())
        return _token_response(grant, refresh_token)


def _form(request) -> dict:
    if request.content_type == "application/json":
        try:
            body = json.loads(request.body[:20000] or b"{}")
        except ValueError:
            return {}
        return (
            {k: v for k, v in body.items() if isinstance(v, str)} if isinstance(body, dict) else {}
        )
    return request.POST.dict()


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def token(request):
    if request.method == "OPTIONS":
        return _cors(HttpResponse(status=204))
    data = _form(request)
    client = OAuthClient.objects.filter(client_id=data.get("client_id", "")).first()
    if not client:
        return _oauth_error("invalid_client", "Unknown client_id.", 401)
    grant_type = data.get("grant_type")
    if grant_type == "authorization_code":
        return _exchange_code(data, client)
    if grant_type == "refresh_token":
        return _refresh(data, client)
    return _oauth_error("unsupported_grant_type", "Use authorization_code or refresh_token.")


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def revoke(request):
    """RFC 7009: always 200, whether or not the token existed."""
    if request.method == "OPTIONS":
        return _cors(HttpResponse(status=204))
    hashed = hash_api_token(_form(request).get("token", ""))
    grant = OAuthGrant.objects.filter(refresh_token_hash=hashed, revoked_at__isnull=True).first()
    if grant:
        grant.revoke()
    else:
        ApiToken.objects.filter(
            token_hash=hashed, oauth_grant__isnull=False, revoked_at__isnull=True
        ).update(revoked_at=timezone.now())
    return _json({})
