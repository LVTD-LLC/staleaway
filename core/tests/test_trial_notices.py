from datetime import timedelta
from unittest.mock import patch

import pytest
from django.core import mail
from django.utils import timezone

from core import tasks
from core.models import Page, Sitemap

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def first_account(django_user_model):
    owner = django_user_model.objects.create_user("owner", "owner@example.com")
    owner.profile.is_grandfathered = True
    owner.profile.save()
    return owner


def set_trial(profile, delta, **fields):
    profile.trial_ends_at = timezone.now() + delta
    for name, value in fields.items():
        setattr(profile, name, value)
    profile.save()


def test_ending_notice_goes_once_two_days_before(profile, settings):
    settings.SITE_URL = "https://staleaway.com"
    set_trial(profile, timedelta(days=5))
    assert tasks.send_trial_notices() == "Trial notices sent: 0 ending, 0 ended"
    profile.user.first_name = "Ada"
    profile.user.save()
    sitemap = Sitemap.objects.create(profile=profile, sitemap_url="https://example.com/sitemap.xml")
    Page.objects.create(profile=profile, sitemap=sitemap, url="https://example.com/a", reviewed=True)
    Page.objects.create(profile=profile, sitemap=sitemap, url="https://example.com/b")
    set_trial(profile, timedelta(hours=40))
    assert tasks.send_trial_notices() == "Trial notices sent: 1 ending, 0 ended"
    assert tasks.send_trial_notices() == "Trial notices sent: 0 ending, 0 ended"
    message = mail.outbox[0]
    assert len(mail.outbox) == 1 and message.to == [profile.user.email]
    assert message.subject == "Your Staleaway trial ends in 2 days"
    assert message.reply_to == ["rasul@staleaway.com"]
    assert message.body.startswith("Hi Ada,") and "https://staleaway.com/billing" in message.body
    assert "tracking 2 pages for you and you have reviewed 1" in message.body and "$5.99" in message.body


def test_ended_notice_goes_once_and_not_for_old_trials(profile):
    set_trial(profile, -timedelta(hours=2))
    assert tasks.send_trial_notices() == "Trial notices sent: 0 ending, 1 ended"
    assert tasks.send_trial_notices() == "Trial notices sent: 0 ending, 0 ended"
    assert mail.outbox[0].subject == "Your Staleaway trial has ended"
    assert "review emails are paused" in mail.outbox[0].body
    assert "You have not added a sitemap yet" in mail.outbox[0].body
    profile.trial_ended_notice_sent_at = None
    set_trial(profile, -timedelta(days=10))
    assert tasks.send_trial_notices() == "Trial notices sent: 0 ending, 0 ended"


@pytest.mark.parametrize(
    "fields",
    [{"is_grandfathered": True}, {"subscription_status": "active"}, {"subscription_status": "trialing"}],
)
def test_no_notice_for_founding_or_paying_accounts(profile, fields):
    for delta in (timedelta(hours=10), -timedelta(hours=10)):
        set_trial(profile, delta, **fields)
        assert tasks.send_trial_notices() == "Trial notices sent: 0 ending, 0 ended"
    assert not mail.outbox


def test_failed_delivery_is_retried_next_run(profile):
    set_trial(profile, timedelta(hours=10))
    with patch("django.core.mail.EmailMessage.send", side_effect=RuntimeError("provider down")):
        assert tasks.send_trial_notices() == "Trial notices sent: 0 ending, 0 ended"
    profile.refresh_from_db()
    assert profile.trial_ending_notice_sent_at is None
    assert tasks.send_trial_notices() == "Trial notices sent: 1 ending, 0 ended"
