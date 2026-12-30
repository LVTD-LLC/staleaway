import json
import re
from unittest.mock import Mock

import pytest
from allauth.account.models import EmailAddress

from core.choices import BlogPostStatus
from core.models import BlogPost, WaitlistEntry
from core.tasks import track_event, try_create_posthog_alias

pytestmark = pytest.mark.django_db


def analytics_config(response):
    match = re.search(
        r'<script id="public-analytics-config" type="application/json">(.*?)</script>',
        response.content.decode(),
        re.S,
    )
    return json.loads(match.group(1)) if match else None


@pytest.mark.parametrize("path", ["/", "/blog", "/uses", "/tools", "/tools/content-review-planner", "/tools/content-inventory-compare", "/tools/last-updated-checker", "/tools/website-text-search", "/tools/content-audit-template", "/for/nonprofits", "/for/documentation", "/for/wordpress"])
def test_only_canonical_public_url_reaches_collector(client, settings, path):
    settings.POSTHOG_API_KEY = "synthetic-public-project-key"
    settings.SITE_URL = "http://testserver"
    response = client.get(path, {"next": "/review-page/123/?token=private-marker"})
    assert response.status_code == 200
    config = analytics_config(response)
    assert config == {
        "api_key": settings.POSTHOG_API_KEY,
        "url": "http://testserver" + path,
        "signup_path": "/waitlist",
    }
    html = response.content.decode()
    assert "posthog.init" not in html
    assert "script.outbound-links" not in html


@pytest.mark.parametrize(
    "path",
    [
        "/accounts/login/", "/accounts/password/reset/",
        "/accounts/password/reset/key/invalid-key/", "/accounts/confirm-email/invalid-key/",
        "/home", "/settings", "/review-page/123/", "/sitemap/123",
        "/blog/missing-private-marker", "/missing-private-marker", "/for/nonprofits/private-marker", "/for/documentation/private-marker", "/for/wordpress/private-marker", "/tools/content-inventory-compare/private-marker",
    ],
)
def test_private_auth_redirect_and_error_responses_have_no_analytics(client, settings, path):
    settings.POSTHOG_API_KEY = "synthetic-public-project-key"
    response = client.get(path, {"next": "/review-page/123/?token=private-marker"}, follow=True)
    assert analytics_config(response) is None
    html = response.content.decode()
    assert "posthog.init" not in html
    assert "script.outbound-links" not in html


@pytest.mark.parametrize("path", ["/", "/blog", "/uses", "/home", "/settings", "/tools", "/tools/content-review-planner", "/tools/content-inventory-compare", "/tools/last-updated-checker", "/tools/website-text-search", "/tools/content-audit-template", "/for/nonprofits", "/for/documentation", "/for/wordpress"])
def test_authenticated_pages_have_no_browser_measurement(auth_client, settings, path):
    settings.POSTHOG_API_KEY = "synthetic-public-project-key"
    from django.contrib.auth import get_user_model
    user = get_user_model().objects.get(username="testuser")
    EmailAddress.objects.create(user=user, email=user.email, primary=True, verified=True)
    response = auth_client.get(path)
    assert response.status_code == 200
    assert analytics_config(response) is None
    assert "posthog.init" not in response.content.decode()
    assert "script.outbound-links" not in response.content.decode()


def test_only_published_article_is_measured(client, settings):
    settings.POSTHOG_API_KEY = "synthetic-public-project-key"
    post = BlogPost.objects.create(title="Draft", slug="draft", content="Body", tags="")
    assert analytics_config(client.get(post.get_absolute_url())) is None
    post.status = BlogPostStatus.PUBLISHED
    post.save()
    assert analytics_config(client.get(post.get_absolute_url()))["url"].endswith("/blog/draft")


def test_missing_key_is_measurement_off(client, settings):
    settings.POSTHOG_API_KEY = ""
    assert analytics_config(client.get("/")) is None


def test_queued_alias_is_noop_even_with_private_legacy_cookie(monkeypatch, profile):
    alias = Mock()
    log = Mock()
    monkeypatch.setattr("core.tasks.posthog.alias", alias)
    monkeypatch.setattr("core.tasks.logger", log)
    assert try_create_posthog_alias(profile.pk, {"sessionid": "private-cookie"})
    alias.assert_not_called()
    assert not log.mock_calls


def test_signup_measurement_ignores_legacy_properties(monkeypatch, profile, settings):
    settings.POSTHOG_API_KEY = "synthetic-public-project-key"
    settings.SITE_URL = "https://staleaway.com"
    capture = Mock(return_value=(True, {}))
    monkeypatch.setattr("core.tasks.posthog.capture", capture)
    private = {
        "$set": {"email": profile.user.email, "username": profile.user.username},
        "$current_url": "https://private.invalid/review?token=private-marker",
        "$host": "private.invalid", "$process_person_profile": True,
    }
    track_event(profile.pk, "user_signed_up", private)
    args, kwargs = capture.call_args
    assert re.fullmatch(r"account_[a-f0-9]{64}", args[0])
    assert kwargs == {
        "event": "user_signed_up",
        "timestamp": profile.user.date_joined,
        "uuid": kwargs["uuid"],
        "properties": {
            "$host": "staleaway.com", "$process_person_profile": False,
            "$geoip_disable": True, "measurement_version": "activation-v1", "source": "server",
        },
    }
    assert profile.user.email not in json.dumps([args, kwargs], default=str)
    track_event(profile.pk, "user_signed_up", {})
    assert capture.call_args[0][0] == args[0]
    capture.reset_mock()
    track_event(profile.pk, "private-event", private)
    capture.assert_not_called()


def test_closed_signup_redirect_drops_private_query(client, settings):
    settings.POSTHOG_API_KEY = "synthetic-public-project-key"
    response = client.get("/accounts/signup/", {"next": "/review-page/123/?token=private-marker"})
    assert response.status_code == 302 and response["Location"] == "/waitlist"
    assert analytics_config(client.get("/waitlist"))["url"].endswith("/waitlist")


def waitlist_receipt(response):
    match = re.search(
        r'<script id="public-waitlist-receipt" type="application/json">(.*?)</script>',
        response.content.decode(),
        re.S,
    )
    return json.loads(match.group(1)) if match else None


@pytest.fixture
def quiet_queue(monkeypatch):
    monkeypatch.setattr("core.views.async_task", Mock())


def test_waitlist_receipt_is_shown_once_and_never_from_the_url(client, settings, quiet_queue):
    settings.POSTHOG_API_KEY = "synthetic-public-project-key"
    assert waitlist_receipt(client.get("/waitlist?joined=1")) is None
    response = client.post(
        "/waitlist", {"email": "reader@example.org", "note": "private-marker", "source": "landing-hero"}
    )
    cookie = response.cookies["waitlist_receipt"]
    assert cookie["httponly"] and cookie["samesite"] == "Lax"
    assert cookie["path"] == "/waitlist" and cookie["max-age"] == 300
    assert "reader" not in cookie.value and "private-marker" not in cookie.value
    first = client.get(response["Location"])
    assert waitlist_receipt(first) == "landing-hero"
    assert first["Cache-Control"] == "private, no-store"
    # The test client ignores cookie paths; a browser only deletes on an exact match.
    deleted = first.cookies["waitlist_receipt"]
    assert (deleted.value, deleted["path"], deleted["max-age"]) == ("", "/waitlist", 0)
    assert "reader@example.org" not in first.content.decode()
    again = client.get(response["Location"])
    assert waitlist_receipt(again) is None
    assert "You are on the list" in again.content.decode()


def test_waitlist_receipt_does_not_reveal_known_addresses(client, settings, user, quiet_queue):
    settings.POSTHOG_API_KEY = "synthetic-public-project-key"
    WaitlistEntry.objects.create(email="pending@example.org")
    pages = []
    for email in ["new@example.org", "pending@example.org", user.email]:
        response = client.post("/waitlist", {"email": email, "source": "landing-footer"})
        pages.append(waitlist_receipt(client.get(response["Location"])))
    assert pages == ["landing-footer"] * 3


@pytest.mark.parametrize(
    "data", [{"email": "bot@example.org", "company": "Acme"}, {"email": "not-an-email"}]
)
def test_rejected_waitlist_forms_leave_no_receipt(client, settings, quiet_queue, data):
    settings.POSTHOG_API_KEY = "synthetic-public-project-key"
    assert "waitlist_receipt" not in client.post("/waitlist", data).cookies


def test_waitlist_receipt_accepts_only_fixed_placements(client, settings, quiet_queue):
    settings.POSTHOG_API_KEY = "synthetic-public-project-key"
    response = client.post("/waitlist", {"email": "a@example.org", "source": "private-marker"})
    page = client.get(response["Location"])
    assert waitlist_receipt(page) == "waitlist" and "private-marker" not in page.content.decode()
    client.cookies["waitlist_receipt"] = "landing-hero"
    assert waitlist_receipt(client.get("/waitlist?joined=1")) is None


@pytest.mark.parametrize("site_url, secure", [("https://staleaway.com", True), ("http://testserver", "")])
def test_waitlist_receipt_is_secure_on_https_sites(client, settings, quiet_queue, site_url, secure):
    settings.POSTHOG_API_KEY = "synthetic-public-project-key"
    settings.SITE_URL = site_url
    response = client.post("/waitlist", {"email": "reader@example.org"})
    assert response.cookies["waitlist_receipt"]["secure"] == secure


def test_waitlist_sets_no_receipt_without_analytics(client, settings, quiet_queue):
    settings.POSTHOG_API_KEY = ""
    response = client.post("/waitlist", {"email": "reader@example.org"})
    assert response.status_code == 302 and "waitlist_receipt" not in response.cookies
