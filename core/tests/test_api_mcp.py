"""REST API v1 and the MCP endpoint share one action registry and one token."""
import json
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.urls import reverse
from django.utils import timezone

from core import mcp, services
from core.models import ApiToken, EmailPreference, Feedback, Page, Sitemap

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def first_account(django_user_model):
    return django_user_model.objects.create_user("owner", "owner@example.com")


@pytest.fixture
def token(profile):
    return ApiToken.issue(profile, "test agent")[1]


@pytest.fixture
def api(client, token):
    def call(method, path, body=None, **extra):
        kwargs = {"HTTP_AUTHORIZATION": f"Bearer {token}", **extra}
        if body is not None:
            kwargs.update(data=json.dumps(body), content_type="application/json")
        return getattr(client, method)("/api/v1" + path, **kwargs)

    return call


@pytest.fixture
def rpc(client, token):
    def call(method, params=None, message_id=1, auth=True, **extra):
        message = {"jsonrpc": "2.0", "method": method}
        if message_id is not None:
            message["id"] = message_id
        if params is not None:
            message["params"] = params
        headers = {"HTTP_AUTHORIZATION": f"Bearer {token}"} if auth else {}
        return client.post("/mcp/", json.dumps(message), content_type="application/json", **headers, **extra)

    return call


@pytest.fixture
def other_account(django_user_model):
    other = django_user_model.objects.create_user("other", "other@example.com").profile
    sitemap = Sitemap.objects.create(profile=other, sitemap_url="https://other.example/sitemap.xml")
    page = Page.objects.create(profile=other, sitemap=sitemap, url="https://other.example/private")
    recipient = EmailPreference.objects.get(profile=other)
    return other, sitemap, page, recipient


def test_tokens_are_hashed_single_use_display_and_revocable(auth_client, profile, client):
    response = auth_client.post(reverse("create_api_token"), {"name": "Laptop agent"})
    assert response["Location"] == "/settings#api"
    record = ApiToken.objects.get(profile=profile)
    from allauth.account.models import EmailAddress

    EmailAddress.objects.create(user=profile.user, email=profile.user.email, verified=True, primary=True)
    page = auth_client.get(reverse("settings")).content.decode()
    plaintext = page.split('style="font-size:15px">')[1].split("<")[0]
    assert plaintext.startswith("sa_") and len(plaintext) > 40
    assert plaintext not in record.token_hash and record.prefix == plaintext[:10]
    assert not ApiToken.objects.filter(token_hash=plaintext).exists()
    assert plaintext not in auth_client.get(reverse("settings")).content.decode()
    assert "Laptop agent" in auth_client.get(reverse("settings")).content.decode()
    ok = client.get("/api/v1/account", HTTP_AUTHORIZATION=f"Bearer {plaintext}")
    assert ok.status_code == 200 and ok.json()["email"] == profile.user.email
    record.refresh_from_db()
    assert record.last_used_at
    assert auth_client.post(reverse("revoke_api_token", args=[record.pk]))["Location"] == "/settings#api"
    assert client.get("/api/v1/account", HTTP_AUTHORIZATION=f"Bearer {plaintext}").status_code == 401


def test_someone_else_cannot_revoke_my_token(client, profile, django_user_model):
    record, _ = ApiToken.issue(profile, "mine")
    client.force_login(django_user_model.objects.create_user("intruder", "i@example.com"))
    client.post(reverse("revoke_api_token", args=[record.pk]))
    record.refresh_from_db()
    assert record.revoked_at is None


@pytest.mark.parametrize(
    "header", [None, "Bearer", "Bearer sa_wrong", "Bearer not-a-token", "Basic abc", "Token sa_x"]
)
def test_api_and_mcp_reject_missing_or_bad_tokens(client, auth_client, header):
    extra = {"HTTP_AUTHORIZATION": header} if header else {}
    # A signed-in browser session alone must not authenticate either endpoint.
    response = auth_client.get("/api/v1/sitemaps", **extra)
    assert response.status_code == 401 and response["WWW-Authenticate"].startswith("Bearer")
    assert response.json()["error"]["code"] == "unauthorized"
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    response = auth_client.post("/mcp/", body, content_type="application/json", **extra)
    assert response.status_code == 401 and response["WWW-Authenticate"].startswith("Bearer")


def test_inactive_user_token_stops_working(api, profile):
    profile.user.is_active = False
    profile.user.save()
    assert api("get", "/account").status_code == 401


def test_openapi_mcp_tools_and_registry_describe_the_same_actions(client, rpc):
    names = {tool.name for tool in services.TOOLS}
    assert len(names) == len(services.TOOLS) == 18
    document = client.get("/api/v1/openapi.json").json()
    operations = {
        operation["operationId"] for item in document["paths"].values() for operation in item.values()
    }
    listed = rpc("tools/list").json()["result"]["tools"]
    assert operations == names == {tool["name"] for tool in listed}
    for tool in listed:
        assert tool["inputSchema"]["type"] == "object" and tool["description"]
    by_name = {tool["name"]: tool for tool in listed}
    assert by_name["delete_sitemap"]["annotations"]["destructiveHint"] is True
    assert by_name["list_pages"]["annotations"]["readOnlyHint"] is True
    assert by_name["add_sitemap"]["inputSchema"]["required"] == ["sitemap_url"]
    docs = client.get(reverse("api_docs")).content.decode()
    assert all(f"<code>{name}</code>" in docs for name in names)


def test_rest_workflow_covers_site_actions(api, profile):
    with patch("core.signals.async_task") as queue:
        created = api("post", "/sitemaps", {"sitemap_url": "https://example.com/sitemap.xml"})
    assert created.status_code == 201 and created.json()["import_status"] == "pending"
    queue.assert_called_once()
    sitemap_id = created.json()["id"]
    assert api("post", "/sitemaps", {"sitemap_url": "https://example.com/sitemap.xml"}).status_code == 409
    assert api("post", "/sitemaps", {"sitemap_url": "not a url"}).json()["error"]["code"] == "invalid_url"
    assert api("post", "/sitemaps", {}).status_code == 422
    sitemap = Sitemap.objects.get(pk=sitemap_id)
    pages = [
        Page.objects.create(profile=profile, sitemap=sitemap, url=f"https://example.com/{name}")
        for name in ["about", "pricing", "terms"]
    ]

    updated = api("patch", f"/sitemaps/{sitemap_id}", {"review_cadence": "weekly", "pages_per_review": 4})
    assert (updated.json()["review_cadence"], updated.json()["pages_per_review"]) == ("weekly", 4)
    assert api("patch", f"/sitemaps/{sitemap_id}", {"pages_per_review": 51}).status_code == 422
    assert api("patch", f"/sitemaps/{sitemap_id}", {"review_cadence": "hourly"}).status_code == 422

    assert api("post", "/pages/needs-review", {"page_ids": [pages[2].pk], "needs_review": False}).json() == {
        "updated": 1, "needs_review": False,
    }
    reviewed = api("post", f"/pages/{pages[0].pk}/reviewed", {})
    assert reviewed.json()["reviewed"] is True and reviewed.json()["reviewed_at"]
    listing = api("get", f"/sitemaps/{sitemap_id}/pages?status=to_review&limit=10").json()
    assert listing["total"] == 1 and listing["pages"][0]["url"].endswith("/pricing")
    assert api("get", f"/sitemaps/{sitemap_id}/pages?status=skipped").json()["total"] == 1
    assert api("get", f"/sitemaps/{sitemap_id}/pages?limit=1&offset=1").json()["pages"][0]["url"].endswith("/pricing")
    assert api("get", f"/sitemaps/{sitemap_id}/pages?limit=500").status_code == 422
    assert api("post", f"/pages/{pages[0].pk}/reviewed", {"reviewed": False}).json()["reviewed_at"] is None
    summary = api("get", f"/sitemaps/{sitemap_id}").json()
    assert (summary["pages_tracked"], summary["pages_reviewed"], summary["pages_remaining"]) == (2, 0, 2)
    assert api("get", "/sitemaps").json()["sitemaps"][0]["id"] == sitemap_id

    recipient = api("post", "/recipients", {"email_address": " Editor@Example.org "})
    assert recipient.status_code == 201 and recipient.json()["email_address"] == "editor@example.org"
    assert api("post", "/recipients", {"email_address": "editor@example.org"}).status_code == 409
    assert api("post", "/recipients", {"email_address": "nope"}).json()["error"]["code"] == "invalid_email"
    recipient_id = recipient.json()["id"]
    assert api("patch", f"/recipients/{recipient_id}", {"enabled": False}).json()["enabled"] is False
    assert len(api("get", "/recipients").json()["recipients"]) == 2
    assert api("delete", f"/recipients/{recipient_id}").json()["deleted"] is True

    account = api("patch", "/account", {"timezone": "Europe/London", "preferred_email_time": "07:30", "first_name": "Ada"})
    assert (account.json()["timezone"], account.json()["preferred_email_time"], account.json()["first_name"]) == (
        "Europe/London", "07:30", "Ada",
    )
    assert api("patch", "/account", {"timezone": "Mars/Olympus"}).json()["error"]["code"] == "invalid_timezone"
    assert api("patch", "/account", {"preferred_email_time": "25:99"}).status_code in {400, 422}

    assert api("post", "/feedback", {"feedback": "More cadences please"}).json() == {"received": True}
    assert Feedback.objects.get().page == "api"
    assert api("put", "/sitemaps").status_code == 405

    assert api("delete", f"/sitemaps/{sitemap_id}").json() == {"deleted": True, "sitemap_id": sitemap_id}
    assert not Page.objects.filter(profile=profile).exists()


def test_other_accounts_are_invisible_through_api_and_mcp(api, rpc, other_account):
    other, sitemap, page, recipient = other_account
    for method, path, body in [
        ("get", f"/sitemaps/{sitemap.pk}", None),
        ("patch", f"/sitemaps/{sitemap.pk}", {"pages_per_review": 9}),
        ("delete", f"/sitemaps/{sitemap.pk}", None),
        ("get", f"/sitemaps/{sitemap.pk}/pages", None),
        ("post", f"/pages/{page.pk}/reviewed", {}),
        ("post", "/pages/needs-review", {"page_ids": [page.pk], "needs_review": False}),
        ("patch", f"/recipients/{recipient.pk}", {"enabled": False}),
        ("delete", f"/recipients/{recipient.pk}", None),
    ]:
        assert api(method, path, body).status_code == 404, (method, path)
    result = rpc("tools/call", {"name": "delete_sitemap", "arguments": {"sitemap_id": sitemap.pk}}).json()["result"]
    assert result["isError"] and json.loads(result["content"][0]["text"])["error"]["code"] == "not_found"
    assert api("get", "/sitemaps").json() == {"sitemaps": []}
    sitemap.refresh_from_db(); page.refresh_from_db(); recipient.refresh_from_db()
    assert (sitemap.pages_per_review, page.reviewed, page.needs_review, recipient.enabled) == (1, False, True, True)


def test_expired_trial_blocks_product_actions_but_not_account_or_billing(api, rpc, profile, settings):
    profile.trial_ends_at = timezone.now() - timedelta(days=1)
    profile.save()
    blocked = api("get", "/sitemaps")
    assert blocked.status_code == 402 and "/billing" in blocked.json()["error"]["message"]
    assert api("post", "/sitemaps", {"sitemap_url": "https://example.com/sitemap.xml"}).status_code == 402
    assert not Sitemap.objects.filter(profile=profile).exists()
    assert api("get", "/account").json()["has_access"] is False
    billing_status = api("get", "/billing").json()
    assert billing_status["access_level"] == "expired" and billing_status["price_per_month_usd"] == "5.99"
    call = rpc("tools/call", {"name": "list_sitemaps"}).json()["result"]
    assert call["isError"] and "payment_required" in call["content"][0]["text"]
    with patch("core.services.billing.create_checkout_url", return_value="https://checkout.stripe.test/c/1"):
        link = api("post", "/billing/checkout")
    assert link.status_code == 200, link.content
    assert link.json()["url"] == "https://checkout.stripe.test/c/1"
    profile.is_grandfathered = True
    profile.save()
    assert api("get", "/sitemaps").status_code == 200
    assert api("post", "/billing/checkout").status_code == 409
    assert api("post", "/billing/portal").status_code == 409


def test_mcp_handshake_and_tool_calls(rpc, profile):
    init = rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
    result = init.json()["result"]
    assert init.status_code == 200 and result["protocolVersion"] == "2025-03-26"
    assert result["serverInfo"]["name"] == "staleaway" and "tools" in result["capabilities"]
    assert rpc("initialize", {"protocolVersion": "1999-01-01"}).json()["result"]["protocolVersion"] == mcp.PROTOCOL_VERSIONS[0]
    note = rpc("notifications/initialized", message_id=None)
    assert note.status_code == 202 and note.content == b""
    assert rpc("ping", message_id="abc").json() == {"jsonrpc": "2.0", "id": "abc", "result": {}}

    with patch("core.signals.async_task"):
        added = rpc("tools/call", {"name": "add_sitemap", "arguments": {"sitemap_url": "https://example.com/sitemap.xml"}})
    payload = added.json()["result"]
    assert payload["isError"] is False
    assert payload["structuredContent"] == json.loads(payload["content"][0]["text"])
    sitemap = Sitemap.objects.get(profile=profile)
    assert payload["structuredContent"]["id"] == sitemap.pk
    page = Page.objects.create(profile=profile, sitemap=sitemap, url="https://example.com/about")
    done = rpc("tools/call", {"name": "set_page_reviewed", "arguments": {"page_id": page.pk}}).json()["result"]
    assert done["structuredContent"]["reviewed"] is True
    page.refresh_from_db()
    assert page.reviewed and page.reviewed_at

    bad_input = rpc("tools/call", {"name": "add_sitemap", "arguments": {}}).json()["result"]
    assert bad_input["isError"] and "sitemap_url" in bad_input["content"][0]["text"]
    assert rpc("tools/call", {"name": "drop_database"}).json()["error"]["code"] == mcp.INVALID_PARAMS
    assert rpc("tools/call", {"name": "list_sitemaps", "arguments": []}).json()["result"]["isError"] is False
    assert rpc("tools/call", {"name": "list_sitemaps", "arguments": "x"}).json()["error"]["code"] == mcp.INVALID_PARAMS
    assert rpc("resources/list").json()["error"]["code"] == mcp.METHOD_NOT_FOUND


def test_mcp_transport_rules(client, rpc, token):
    assert client.get("/mcp/").status_code == 405
    assert rpc("ping", HTTP_ORIGIN="https://evil.example").status_code == 403
    assert rpc("ping", HTTP_ORIGIN="http://testserver").status_code == 200
    auth = {"HTTP_AUTHORIZATION": f"Bearer {token}"}
    assert client.post("/mcp/", "{not json", content_type="application/json", **auth).json()["error"]["code"] == mcp.PARSE_ERROR
    assert client.post("/mcp/", "[]", content_type="application/json", **auth).status_code == 400
    assert client.post("/mcp/", '{"id": 1, "method": "ping"}', content_type="application/json", **auth).json()["error"]["code"] == mcp.INVALID_REQUEST
    assert client.post("/mcp", json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}), content_type="application/json", **auth).status_code == 200
    assert client.post("/mcp/", "x" * 70000, content_type="application/json", **auth).status_code == 413


def test_agent_setup_prompt_is_offered_where_people_connect_agents(client, auth_client, profile, settings):
    from allauth.account.models import EmailAddress

    settings.SITE_URL = "https://staleaway.com"
    EmailAddress.objects.create(user=profile.user, email=profile.user.email, verified=True, primary=True)
    Sitemap.objects.create(profile=profile, sitemap_url="https://example.com/sitemap.xml")
    for response in [
        auth_client.get(reverse("home")),
        auth_client.get(reverse("settings")),
        auth_client.get(reverse("api_docs")),
        auth_client.get(reverse("landing_page")),
    ]:
        html = response.content.decode()
        assert html.count('data-controller="clipboard"') == 1
        assert "Give your AI agent access" in html and 'data-action="clipboard#copy"' in html
        prompt = html.split('data-clipboard-target="source">')[1].split("</pre>")[0]
        assert prompt.startswith("Connect yourself to my Staleaway account.")
        assert "https://staleaway.com/mcp/" in prompt and "https://staleaway.com/docs/api" in prompt
        assert "{{" not in prompt and "sa_" not in prompt
        # Every tool the prompt names must exist.
        for name in ["get_account", "list_sitemaps", "set_page_reviewed"]:
            assert name in prompt and name in services.TOOLS_BY_NAME
