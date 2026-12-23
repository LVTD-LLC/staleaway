"""OAuth for MCP: discovery, registration, consent, PKCE, rotation and revocation."""
import base64
import hashlib
import json
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from core import oauth
from core.models import ApiToken, OAuthClient, OAuthCode, OAuthGrant

pytestmark = pytest.mark.django_db

VERIFIER = "v" * 64
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).rstrip(b"=").decode()
REDIRECT = "http://localhost:53124/callback"


@pytest.fixture(autouse=True)
def first_account(django_user_model, settings):
    settings.SITE_URL = "http://testserver"
    return django_user_model.objects.create_user("owner", "owner@example.com")


@pytest.fixture
def app(client):
    response = client.post(
        reverse("oauth_register"),
        json.dumps({"client_name": "Desk Agent", "redirect_uris": [REDIRECT]}),
        content_type="application/json",
    )
    assert response.status_code == 201
    return OAuthClient.objects.get(client_id=response.json()["client_id"])


def params(app, **overrides):
    values = {
        "response_type": "code", "client_id": app.client_id, "redirect_uri": REDIRECT,
        "code_challenge": CHALLENGE, "code_challenge_method": "S256", "state": "xyz",
        "resource": "http://testserver/mcp/",
    }
    values.update(overrides)
    return {k: v for k, v in values.items() if v is not None}


def approve(auth_client, app, **overrides):
    response = auth_client.post(reverse("oauth_authorize"), {**params(app, **overrides), "decision": "approve"})
    assert response.status_code == 302
    query = parse_qs(urlsplit(response["Location"]).query)
    assert query["state"] == ["xyz"]
    return query["code"][0]


def exchange(client, app, code_value, **overrides):
    data = {"grant_type": "authorization_code", "client_id": app.client_id, "code": code_value,
            "redirect_uri": REDIRECT, "code_verifier": VERIFIER}
    data.update(overrides)
    return client.post(reverse("oauth_token"), data)


def test_discovery_documents_and_mcp_challenge(client):
    resource = client.get("/.well-known/oauth-protected-resource").json()
    assert resource == client.get("/.well-known/oauth-protected-resource/mcp").json()
    assert resource["resource"] == "http://testserver/mcp/"
    assert resource["authorization_servers"] == ["http://testserver"]
    server = client.get("/.well-known/oauth-authorization-server")
    assert server["Access-Control-Allow-Origin"] == "*"
    meta = server.json()
    assert meta["issuer"] == "http://testserver"
    assert meta["code_challenge_methods_supported"] == ["S256"]
    assert meta["token_endpoint_auth_methods_supported"] == ["none"]
    for key in ["authorization_endpoint", "token_endpoint", "registration_endpoint"]:
        path = urlsplit(meta[key]).path
        assert client.options(path).status_code != 404
    challenge = client.post("/mcp/", "{}", content_type="application/json")
    assert challenge.status_code == 401
    assert 'resource_metadata="http://testserver/.well-known/oauth-protected-resource"' in challenge["WWW-Authenticate"]


@pytest.mark.parametrize(
    ("uris", "ok"),
    [
        (["https://app.example/cb"], True), (["http://127.0.0.1:8080/cb"], True),
        (["cursor://anysphere.cursor-mcp/oauth/callback"], True),
        (["http://evil.example/cb"], False), (["javascript:alert(1)"], False),
        (["data:text/html,x"], False), (["https://app.example/cb#frag"], False),
        ([], False), (["https://a.example/cb"] * 11, False), ("https://app.example/cb", False),
        ([42], False), (["https:// spaced.example/cb"], False),
    ],
)
def test_registration_validates_redirect_uris(client, uris, ok):
    response = client.post(reverse("oauth_register"), json.dumps({"redirect_uris": uris}), content_type="application/json")
    assert response.status_code == (201 if ok else 400)
    assert OAuthClient.objects.exists() == ok


def test_registration_rejects_confidential_clients_bad_json_and_floods(client, monkeypatch):
    post = lambda body: client.post(reverse("oauth_register"), body, content_type="application/json")  # noqa: E731
    assert post(json.dumps({"redirect_uris": [REDIRECT], "token_endpoint_auth_method": "client_secret_basic"})).status_code == 400
    assert post("not json").status_code == 400
    assert post("[]").status_code == 400
    monkeypatch.setattr(oauth, "REGISTRATIONS_PER_HOUR", 2)
    from django.core.cache import cache

    cache.clear()
    codes = [post(json.dumps({"redirect_uris": [REDIRECT]})).status_code for _ in range(4)]
    assert codes == [201, 201, 429, 429]


def test_authorize_never_redirects_to_unregistered_addresses(auth_client, app):
    for overrides in [{"client_id": "sac_unknown"}, {"redirect_uri": "https://evil.example/cb"},
                      {"redirect_uri": REDIRECT + "/extra"}]:
        for method in ("get", "post"):
            response = getattr(auth_client, method)(reverse("oauth_authorize"), params(app, **overrides))
            assert response.status_code == 400 and "Location" not in response
            assert b"could not be connected" in response.content
    assert not OAuthCode.objects.exists()


@pytest.mark.parametrize(
    ("overrides", "error"),
    [
        ({"response_type": "token"}, "unsupported_response_type"),
        ({"code_challenge": None}, "invalid_request"),
        ({"code_challenge_method": "plain"}, "invalid_request"),
        ({"code_challenge_method": None}, "invalid_request"),
        ({"resource": "https://other.example/mcp"}, "invalid_target"),
    ],
)
def test_authorize_reports_request_errors_to_the_app(auth_client, app, overrides, error):
    response = auth_client.get(reverse("oauth_authorize"), params(app, **overrides))
    query = parse_qs(urlsplit(response["Location"]).query)
    assert response["Location"].startswith(REDIRECT) and query["error"] == [error] and query["state"] == ["xyz"]


def test_consent_requires_sign_in_and_an_explicit_decision(client, auth_client, app, profile):
    client = Client()  # the shared test client is signed in through auth_client
    anonymous = client.get(reverse("oauth_authorize"), params(app))
    assert anonymous.status_code == 302 and anonymous["Location"].startswith("/accounts/login/?next=")
    assert "client_id" in anonymous["Location"]
    assert client.post(reverse("oauth_authorize"), {**params(app), "decision": "approve"})["Location"].startswith("/accounts/login/")

    page = auth_client.get(reverse("oauth_authorize"), params(app, client_id=app.client_id))
    html = page.content.decode()
    assert page.status_code == 200 and page["Cache-Control"] == "no-store"
    assert "Allow Desk Agent to use your Staleaway account?" in html
    assert "localhost:53124" in html and profile.user.email in html
    assert 'name="csrfmiddlewaretoken"' in html and not OAuthCode.objects.exists()

    denied = auth_client.post(reverse("oauth_authorize"), {**params(app), "decision": "deny"})
    assert parse_qs(urlsplit(denied["Location"]).query)["error"] == ["access_denied"]
    no_decision = auth_client.post(reverse("oauth_authorize"), params(app))
    assert "error=access_denied" in no_decision["Location"] and not OAuthCode.objects.exists()

    strict = Client(enforce_csrf_checks=True)
    strict.force_login(profile.user)
    assert strict.post(reverse("oauth_authorize"), {**params(app), "decision": "approve"}).status_code == 403
    assert not OAuthCode.objects.exists()


def test_client_name_is_escaped_on_the_consent_screen(auth_client, client):
    response = client.post(reverse("oauth_register"), json.dumps({"client_name": "<script>x</script>", "redirect_uris": [REDIRECT]}), content_type="application/json")
    evil = OAuthClient.objects.get(client_id=response.json()["client_id"])
    html = auth_client.get(reverse("oauth_authorize"), params(evil)).content.decode()
    assert "<script>x</script>" not in html and "&lt;script&gt;" in html


def test_full_flow_issues_working_expiring_tokens(auth_client, client, app, profile):
    code = approve(auth_client, app)
    stored = OAuthCode.objects.get()
    assert code not in (stored.code_hash, stored.code_challenge) and len(stored.code_hash) == 64
    response = exchange(client, app, code)
    body = response.json()
    assert response.status_code == 200 and response["Cache-Control"] == "no-store"
    assert body["token_type"] == "Bearer" and body["expires_in"] == 3600 and body["scope"] == "staleaway"
    access, refresh = body["access_token"], body["refresh_token"]
    grant = OAuthGrant.objects.get()
    assert refresh != grant.refresh_token_hash and grant.profile == profile

    listed = client.post("/mcp/", json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}),
                         content_type="application/json", HTTP_AUTHORIZATION=f"Bearer {access}")
    assert len(listed.json()["result"]["tools"]) == 18
    assert client.get("/api/v1/account", HTTP_AUTHORIZATION=f"Bearer {access}").json()["email"] == profile.user.email
    # Refresh tokens are not access tokens.
    assert client.get("/api/v1/account", HTTP_AUTHORIZATION=f"Bearer {refresh}").status_code == 401

    ApiToken.objects.filter(oauth_grant=grant).update(expires_at=timezone.now() - timedelta(seconds=1))
    assert client.get("/api/v1/account", HTTP_AUTHORIZATION=f"Bearer {access}").status_code == 401

    from allauth.account.models import EmailAddress

    EmailAddress.objects.create(user=profile.user, email=profile.user.email, verified=True, primary=True)
    settings_page = auth_client.get(reverse("settings")).content.decode()
    assert "Desk Agent" in settings_page and "Disconnect" in settings_page
    assert "No tokens yet." in settings_page  # OAuth access tokens are not listed as personal tokens


@pytest.mark.parametrize(
    "overrides",
    [
        {"code_verifier": "w" * 64}, {"code_verifier": ""}, {"code_verifier": "short"},
        {"redirect_uri": "http://localhost:53124/other"}, {"code": "wrong"},
        {"resource": "https://other.example/"},
    ],
)
def test_token_exchange_rejects_mismatches_without_burning_the_code(auth_client, client, app, overrides):
    code = approve(auth_client, app)
    response = exchange(client, app, code, **overrides)
    assert response.status_code == 400 and response.json()["error"] in {"invalid_grant", "invalid_target"}
    assert not OAuthGrant.objects.exists()
    assert exchange(client, app, code).status_code == 200


def test_code_is_single_use_bound_to_client_and_short_lived(auth_client, client, app):
    other = OAuthClient.objects.create(name="Other", redirect_uris=[REDIRECT])
    code = approve(auth_client, app)
    assert exchange(client, other, code).json()["error"] == "invalid_grant"
    assert exchange(client, app, code, client_id="sac_nope").status_code == 401
    first = exchange(client, app, code).json()
    replay = exchange(client, app, code)
    assert replay.json()["error"] == "invalid_grant"
    # Replaying a code withdraws the tokens its first use obtained.
    assert OAuthGrant.objects.get().revoked_at
    assert client.get("/api/v1/account", HTTP_AUTHORIZATION=f"Bearer {first['access_token']}").status_code == 401

    expired = approve(auth_client, app)
    OAuthCode.objects.filter(used_at__isnull=True).update(expires_at=timezone.now() - timedelta(seconds=1))
    assert exchange(client, app, expired).json()["error"] == "invalid_grant"
    assert client.post(reverse("oauth_token"), {"grant_type": "password", "client_id": app.client_id}).json()["error"] == "unsupported_grant_type"


def test_refresh_rotates_and_replay_revokes_everything(auth_client, client, app):
    first = exchange(client, app, approve(auth_client, app)).json()
    refresh = lambda token, cid=None: client.post(reverse("oauth_token"), {  # noqa: E731
        "grant_type": "refresh_token", "client_id": cid or app.client_id, "refresh_token": token})
    other = OAuthClient.objects.create(name="Other", redirect_uris=[REDIRECT])
    assert refresh(first["refresh_token"], other.client_id).json()["error"] == "invalid_grant"
    second = refresh(first["refresh_token"]).json()
    assert second["refresh_token"] != first["refresh_token"] and second["access_token"] != first["access_token"]
    account = lambda token: client.get("/api/v1/account", HTTP_AUTHORIZATION=f"Bearer {token}").status_code  # noqa: E731
    assert (account(first["access_token"]), account(second["access_token"])) == (401, 200)
    # The old refresh token shows up again: treat the grant as stolen.
    assert refresh(first["refresh_token"]).json()["error"] == "invalid_grant"
    assert account(second["access_token"]) == 401
    assert refresh(second["refresh_token"]).json()["error"] == "invalid_grant"
    assert refresh("sar_unknown").json()["error"] == "invalid_grant"


def test_refresh_stops_for_expired_grants_and_deactivated_users(auth_client, client, app, profile):
    tokens = exchange(client, app, approve(auth_client, app)).json()
    data = {"grant_type": "refresh_token", "client_id": app.client_id, "refresh_token": tokens["refresh_token"]}
    profile.user.is_active = False
    profile.user.save()
    assert client.post(reverse("oauth_token"), data).json()["error"] == "invalid_grant"
    profile.user.is_active = True
    profile.user.save()
    OAuthGrant.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    assert client.post(reverse("oauth_token"), data).json()["error"] == "invalid_grant"


def test_disconnecting_from_settings_or_revocation_endpoint(auth_client, client, app, profile, django_user_model):
    tokens = exchange(client, app, approve(auth_client, app)).json()
    grant = OAuthGrant.objects.get()
    account = lambda: client.get("/api/v1/account", HTTP_AUTHORIZATION=f"Bearer {tokens['access_token']}").status_code  # noqa: E731

    intruder_client = Client()
    intruder_client.force_login(django_user_model.objects.create_user("intruder", "i@example.com"))
    intruder_client.post(reverse("disconnect_oauth_app", args=[grant.pk]))
    assert account() == 200
    assert auth_client.get(reverse("disconnect_oauth_app", args=[grant.pk])).status_code == 405
    assert auth_client.post(reverse("disconnect_oauth_app", args=[grant.pk]))["Location"] == "/settings#api"
    assert account() == 401
    refresh = client.post(reverse("oauth_token"), {"grant_type": "refresh_token", "client_id": app.client_id, "refresh_token": tokens["refresh_token"]})
    assert refresh.json()["error"] == "invalid_grant"

    again = exchange(client, app, approve(auth_client, app)).json()
    assert client.post(reverse("oauth_revoke"), {"token": "unknown"}).status_code == 200
    assert client.post(reverse("oauth_revoke"), {"token": again["refresh_token"]}).status_code == 200
    assert client.get("/api/v1/account", HTTP_AUTHORIZATION=f"Bearer {again['access_token']}").status_code == 401


def test_personal_tokens_cannot_be_revoked_through_the_public_endpoint(client, profile):
    _, personal = ApiToken.issue(profile, "script")
    assert client.post(reverse("oauth_revoke"), {"token": personal}).status_code == 200
    assert client.get("/api/v1/account", HTTP_AUTHORIZATION=f"Bearer {personal}").status_code == 200
