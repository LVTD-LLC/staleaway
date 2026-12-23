"""Invite-only signup, the free trial and what an expired account can still do."""
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock, patch

import pytest
from allauth.account.models import EmailAddress
from django.core import mail
from django.urls import reverse
from django.utils import timezone

from core import tasks, waitlist
from core.choices import AccessLevel, ProfileStates, WaitlistStatus
from core.models import Page, Sitemap, WaitlistEntry

pytestmark = pytest.mark.django_db

PASSWORD = "a-long-unusual-test-password-782!"


@pytest.fixture(autouse=True)
def first_account(django_user_model):
    """The first account ever created is promoted to superuser; tests here need a regular one."""
    return django_user_model.objects.create_user("owner", "owner@example.com")


def expire(profile):
    profile.trial_ends_at = timezone.now() - timedelta(minutes=1)
    profile.save(update_fields=["trial_ends_at"])


# --- waitlist -------------------------------------------------------------------------


def test_waitlist_records_request_once_and_notifies(client):
    with patch("core.views.async_task") as queue:
        for _ in range(2):
            response = client.post(
                reverse("waitlist"),
                {"email": " Reader@Example.org ", "name": "Ada", "website": "example.org", "note": "Pricing pages"},
            )
            assert response.status_code == 302 and response["Location"] == "/waitlist?joined=1"
    entry = WaitlistEntry.objects.get()
    assert (entry.email, entry.name, entry.status) == ("reader@example.org", "Ada", "pending")
    queue.assert_called_once_with(
        "core.tasks.notify_waitlist_signup", entry.pk, group="Waitlist Notification"
    )
    assert "You are on the list" in client.get("/waitlist?joined=1").content.decode()


def test_waitlist_does_not_reveal_existing_accounts_or_store_bots(client, user):
    with patch("core.views.async_task") as queue:
        existing = client.post(reverse("waitlist"), {"email": user.email.upper()})
        bot = client.post(reverse("waitlist"), {"email": "bot@example.org", "company": "Acme"})
    assert existing["Location"] == bot["Location"] == "/waitlist?joined=1"
    assert not WaitlistEntry.objects.exists()
    queue.assert_not_called()


def test_waitlist_rejects_invalid_email(client):
    response = client.post(reverse("waitlist"), {"email": "not-an-email"})
    assert response.status_code == 200 and b'aria-invalid="true"' in response.content
    assert not WaitlistEntry.objects.exists()


def test_notification_reaches_rasul_by_email_and_apprise(settings, monkeypatch):
    settings.WAITLIST_NOTIFY_EMAIL = "rasul@staleaway.com"
    settings.APPRISE_NOTIFY_URL = "https://apprise.invalid/notify/key"
    post = Mock()
    monkeypatch.setattr("requests.post", post)
    entry = WaitlistEntry.objects.create(email="reader@example.org", name="Ada", note="Docs")
    result = tasks.notify_waitlist_signup(entry.pk)
    assert result == "Waitlist notification delivered via: email, apprise"
    message = mail.outbox[0]
    assert message.to == ["rasul@staleaway.com"] and message.reply_to == ["reader@example.org"]
    assert "reader@example.org" in message.subject and "Docs" in message.body
    assert post.call_args.args == ("https://apprise.invalid/notify/key",)
    assert "reader@example.org" in post.call_args.kwargs["json"]["body"]


def test_notification_survives_apprise_outage(settings, monkeypatch):
    import requests

    settings.APPRISE_NOTIFY_URL = "https://apprise.invalid/notify/key"
    monkeypatch.setattr("requests.post", Mock(side_effect=requests.ConnectionError()))
    entry = WaitlistEntry.objects.create(email="reader@example.org")
    assert tasks.notify_waitlist_signup(entry.pk) == "Waitlist notification delivered via: email"


# --- invitations ----------------------------------------------------------------------


def test_signup_is_closed_without_an_invitation(client, django_user_model):
    assert client.get(reverse("account_signup"))["Location"] == "/waitlist"
    response = client.post(
        reverse("account_signup"),
        {"username": "gatecrasher", "email": "x@example.org", "password1": PASSWORD, "password2": PASSWORD},
    )
    assert response["Location"] == "/waitlist"
    assert not django_user_model.objects.filter(username="gatecrasher").exists()
    pending = WaitlistEntry.objects.create(email="pending@example.org")
    assert client.get(pending.get_invite_url())["Location"] == "/waitlist"
    assert client.get("/invite/unknown-token/")["Location"] == "/waitlist"
    assert client.get(reverse("account_signup"))["Location"] == "/waitlist"


def test_invite_email_then_signup_starts_trial(client, settings, django_user_model):
    settings.SITE_URL = "https://staleaway.com"
    settings.ACCOUNT_EMAIL_VERIFICATION = "none"
    entry = WaitlistEntry.objects.create(email="reader@example.org", name="Ada Reader")
    assert waitlist.send_invite(entry)
    entry.refresh_from_db()
    assert entry.status == WaitlistStatus.INVITED and entry.invited_at
    message = mail.outbox[0]
    assert message.to == ["reader@example.org"] and message.reply_to == ["rasul@staleaway.com"]
    assert message.body.startswith("Hi Ada,")
    assert f"https://staleaway.com/invite/{entry.invite_token}/" in message.body
    assert "7-day free trial" in message.body and "$5.99" in message.body

    assert client.get(entry.get_invite_url())["Location"] == reverse("account_signup")
    page = client.get(reverse("account_signup")).content.decode()
    assert 'value="reader@example.org"' in page and "7-day free trial" in page
    response = client.post(
        reverse("account_signup"),
        {"username": "ada", "email": "reader@example.org", "password1": PASSWORD, "password2": PASSWORD},
    )
    assert response.status_code == 302
    user = django_user_model.objects.get(username="ada")
    entry.refresh_from_db()
    assert entry.status == WaitlistStatus.ACCEPTED and entry.user == user and entry.accepted_at
    assert EmailAddress.objects.get(user=user).verified
    profile = user.profile
    assert profile.access_level == AccessLevel.TRIAL and not profile.is_grandfathered
    assert profile.trial_days_left == 7
    assert timedelta(days=6, hours=23) < profile.trial_ends_at - timezone.now() <= timedelta(days=7)

    # The link works once.
    client.logout()
    assert client.get(entry.get_invite_url())["Location"] == reverse("account_login")
    assert client.get(reverse("account_signup"))["Location"] == "/waitlist"
    assert not waitlist.send_invite(entry)


def test_only_superusers_can_invite_from_the_admin_panel(client, auth_client, user):
    entry = WaitlistEntry.objects.create(email="reader@example.org")
    url = reverse("send_waitlist_invite", args=[entry.pk])
    assert auth_client.post(url).status_code == 302
    assert auth_client.get(url).status_code == 405
    entry.refresh_from_db()
    assert entry.status == WaitlistStatus.PENDING and not mail.outbox
    user.is_staff = user.is_superuser = True
    user.save()
    assert auth_client.post(url)["Location"] == reverse("admin_panel")
    entry.refresh_from_db()
    assert entry.status == WaitlistStatus.INVITED and len(mail.outbox) == 1
    panel = auth_client.get(reverse("admin_panel")).content.decode()
    assert "reader@example.org" in panel and "Resend" in panel


# --- access ---------------------------------------------------------------------------


def test_access_levels(profile):
    assert profile.access_level == AccessLevel.TRIAL and profile.has_access
    expire(profile)
    assert profile.access_level == AccessLevel.EXPIRED and not profile.has_access
    assert profile.trial_days_left == 0
    for status in ["active", "trialing", "past_due"]:
        profile.subscription_status = status
        assert profile.access_level == AccessLevel.SUBSCRIBED
    for status in ["canceled", "unpaid", "incomplete", "incomplete_expired", "paused", ""]:
        profile.subscription_status = status
        assert profile.access_level == AccessLevel.EXPIRED
    profile.is_grandfathered = True
    assert profile.access_level == AccessLevel.GRANDFATHERED and profile.has_access


@pytest.mark.parametrize("state", ProfileStates.values)
def test_founding_accounts_keep_everything_whatever_their_old_state(auth_client, profile, state):
    profile.state = state
    profile.is_grandfathered = True
    profile.trial_ends_at = None
    profile.save()
    with patch("core.views.async_task"):
        response = auth_client.post(reverse("home"), {"sitemap_url": "https://example.com/sitemap.xml"})
    assert response.status_code == 302 and response["Location"] == reverse("home")
    sitemap = Sitemap.objects.get(profile=profile)
    assert auth_client.get(reverse("sitemap_detail", args=[sitemap.pk])).status_code == 200
    billing = auth_client.get(reverse("billing")).content.decode()
    assert "Pro, on the house" in billing and "Subscribe for" not in billing
    assert "left in your free trial" not in auth_client.get(reverse("home")).content.decode()


def test_trial_shows_days_left_and_expired_account_is_sent_to_billing(auth_client, profile, settings):
    settings.STRIPE_SECRET_KEY, settings.STRIPE_PRICE_ID = "sk_test_x", "price_x"
    sitemap = Sitemap.objects.create(profile=profile, sitemap_url="https://example.com/sitemap.xml")
    page = Page.objects.create(profile=profile, sitemap=sitemap, url="https://example.com/about")
    home = auth_client.get(reverse("home")).content.decode()
    assert "7 days left in your free trial" in home
    assert "Free trial: 7 days left" in auth_client.get(reverse("billing")).content.decode()

    expire(profile)
    for name, args in [("home", []), ("sitemap_detail", [sitemap.pk])]:
        assert auth_client.get(reverse(name, args=args))["Location"] == reverse("billing")
    response = auth_client.post(reverse("home"), {"sitemap_url": "https://example.com/other.xml"})
    assert response["Location"] == reverse("billing") and Sitemap.objects.count() == 1
    billing = auth_client.get(reverse("billing")).content.decode()
    assert "Your trial has ended" in billing and "Subscribe for $5.99/month" in billing
    # Account settings and saved review links keep working so nothing is held hostage.
    EmailAddress.objects.create(user=profile.user, email=profile.user.email, verified=True, primary=True)
    assert auth_client.get(reverse("settings")).status_code == 200
    assert auth_client.get(reverse("review_page_redirect", args=[page.pk]))["Location"] == page.url


def test_superuser_is_never_locked_out(auth_client, user, profile):
    expire(profile)
    user.is_superuser = True
    user.save()
    assert auth_client.get(reverse("home")).status_code == 200


def test_anonymous_visitors_are_asked_to_sign_in(client):
    for name in ["home", "billing"]:
        assert client.get(reverse(name))["Location"].startswith(reverse("account_login"))
    for name in ["billing_checkout", "billing_portal"]:
        assert client.post(reverse(name))["Location"].startswith(reverse("account_login"))


def test_reminders_pause_without_access_and_resume_with_it(profile):
    Sitemap.objects.create(profile=profile, sitemap_url="https://example.com/sitemap.xml")
    nine = datetime(2026, 12, 23, 9, 0, tzinfo=UTC)

    def scheduled():
        with patch.object(tasks.timezone, "now", return_value=nine), patch.object(tasks, "async_task") as queue:
            tasks.schedule_review_emails()
        return queue.call_count

    profile.trial_ends_at = nine + timedelta(days=1)
    profile.save()
    assert scheduled() == 1
    profile.trial_ends_at = nine - timedelta(days=1)
    profile.save()
    with patch("django.utils.timezone.now", return_value=nine):
        assert scheduled() == 0
        profile.subscription_status = "active"
        profile.save()
        assert scheduled() == 1
        profile.subscription_status = "canceled"
        profile.is_grandfathered = True
        profile.save()
        assert scheduled() == 1


def test_public_pages_state_the_offer(client):
    landing = client.get(reverse("landing_page")).content.decode()
    assert "All features are free" not in landing and 'href="/waitlist"' in landing
    assert 'href="/accounts/signup/"' not in landing
    pricing = client.get(reverse("pricing")).content.decode()
    assert "$5.99" in pricing and "7-day free trial" in pricing
    sitemap = client.get("/sitemap.xml").content.decode()
    assert "/pricing</loc>" in sitemap and "/waitlist</loc>" in sitemap
