"""Stripe checkout, portal and webhook handling. No test here reaches Stripe."""
import json
import time
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest
import stripe
from django.urls import reverse
from django.utils import timezone

from core import billing
from core.choices import AccessLevel

pytestmark = pytest.mark.django_db

SECRET = "whsec_test_secret"


@pytest.fixture(autouse=True)
def first_account(django_user_model):
    """The first account ever created is promoted to superuser; tests here need a regular one."""
    return django_user_model.objects.create_user("owner", "owner@example.com")


@pytest.fixture
def stripe_client(settings, monkeypatch):
    settings.STRIPE_SECRET_KEY = "sk_test_x"
    settings.STRIPE_PRICE_ID = "price_pro"
    settings.STRIPE_WEBHOOK_SECRET = SECRET
    settings.SITE_URL = "https://staleaway.com"
    client = Mock()
    client.customers.create.return_value = Mock(id="cus_new")
    client.checkout.sessions.create.return_value = Mock(url="https://checkout.stripe.test/c/1")
    client.billing_portal.sessions.create.return_value = Mock(url="https://billing.stripe.test/p/1")
    monkeypatch.setattr(billing, "_client", lambda: client)
    return client


def subscription(status="active", sub_id="sub_1", customer="cus_new", period_end=1800000000, **extra):
    return {
        "id": sub_id, "object": "subscription", "status": status, "customer": customer,
        "cancel_at_period_end": False, "metadata": {},
        "items": {"data": [{"current_period_end": period_end}]}, **extra,
    }


def post_event(client, event_type, obj, secret=SECRET):
    payload = json.dumps({"id": "evt_1", "object": "event", "type": event_type, "data": {"object": obj}})
    stamp = int(time.time())
    signature = stripe.WebhookSignature._compute_signature(f"{stamp}.{payload}", secret)
    return client.post(
        reverse("stripe_webhook"), payload, content_type="application/json",
        HTTP_STRIPE_SIGNATURE=f"t={stamp},v1={signature}",
    )


def test_checkout_creates_customer_once_and_defers_first_charge_to_trial_end(auth_client, profile, stripe_client):
    response = auth_client.post(reverse("billing_checkout"))
    assert response["Location"] == "https://checkout.stripe.test/c/1"
    profile.refresh_from_db()
    assert profile.stripe_customer_id == "cus_new"
    assert stripe_client.customers.create.call_args.kwargs["params"]["email"] == profile.user.email
    params = stripe_client.checkout.sessions.create.call_args.kwargs["params"]
    assert params["mode"] == "subscription" and params["customer"] == "cus_new"
    assert params["line_items"] == [{"price": "price_pro", "quantity": 1}]
    assert params["client_reference_id"] == str(profile.pk)
    assert params["success_url"] == "https://staleaway.com/billing?checkout=success"
    assert params["subscription_data"]["trial_end"] == int(profile.trial_ends_at.timestamp())
    auth_client.post(reverse("billing_checkout"))
    assert stripe_client.customers.create.call_count == 1


@pytest.mark.parametrize("remaining", [timedelta(hours=40), timedelta(days=-3)])
def test_checkout_charges_now_when_trial_is_nearly_or_fully_over(auth_client, profile, stripe_client, remaining):
    profile.trial_ends_at = timezone.now() + remaining
    profile.save()
    auth_client.post(reverse("billing_checkout"))
    params = stripe_client.checkout.sessions.create.call_args.kwargs["params"]
    assert "trial_end" not in params["subscription_data"]


def test_checkout_skipped_for_founding_and_subscribed_accounts(auth_client, profile, stripe_client):
    profile.is_grandfathered = True
    profile.save()
    assert auth_client.post(reverse("billing_checkout"))["Location"] == reverse("billing")
    profile.is_grandfathered, profile.subscription_status = False, "active"
    profile.save()
    assert auth_client.post(reverse("billing_checkout"))["Location"] == reverse("billing")
    stripe_client.checkout.sessions.create.assert_not_called()
    assert auth_client.get(reverse("billing_checkout")).status_code == 405


def test_checkout_failure_keeps_person_on_billing_without_leaking_details(auth_client, stripe_client):
    stripe_client.checkout.sessions.create.side_effect = RuntimeError("sk_test_x private detail")
    response = auth_client.post(reverse("billing_checkout"), follow=True)
    html = response.content.decode()
    assert "Checkout is unavailable right now" in html and "private detail" not in html


def test_unconfigured_billing_explains_itself(auth_client, profile, settings):
    settings.STRIPE_SECRET_KEY = settings.STRIPE_PRICE_ID = ""
    html = auth_client.get(reverse("billing")).content.decode()
    assert "Checkout is being set up" in html and "Subscribe for" not in html
    assert auth_client.post(reverse("billing_checkout"))["Location"] == reverse("billing")


def test_portal_needs_a_customer(auth_client, profile, stripe_client):
    assert auth_client.post(reverse("billing_portal"))["Location"] == reverse("billing")
    stripe_client.billing_portal.sessions.create.assert_not_called()
    profile.stripe_customer_id = "cus_new"
    profile.save()
    assert auth_client.post(reverse("billing_portal"))["Location"] == "https://billing.stripe.test/p/1"
    params = stripe_client.billing_portal.sessions.create.call_args.kwargs["params"]
    assert params == {"customer": "cus_new", "return_url": "https://staleaway.com/billing"}


def test_webhook_rejects_bad_signatures_and_missing_config(client, profile, stripe_client, settings):
    assert post_event(client, "customer.subscription.updated", subscription(), secret="whsec_wrong").status_code == 400
    assert client.post(reverse("stripe_webhook"), "{}", content_type="application/json").status_code == 400
    assert client.get(reverse("stripe_webhook")).status_code == 405
    settings.STRIPE_WEBHOOK_SECRET = ""
    assert post_event(client, "customer.subscription.updated", subscription()).status_code == 503
    profile.refresh_from_db()
    assert profile.subscription_status == ""


def test_checkout_completed_activates_subscription(client, profile, stripe_client, sync_state_transitions):
    profile.trial_ends_at = timezone.now() - timedelta(days=1)
    profile.save()
    stripe_client.subscriptions.retrieve.return_value = subscription()
    session = {"id": "cs_1", "mode": "subscription", "subscription": "sub_1", "customer": "cus_new",
               "client_reference_id": str(profile.pk)}
    response = post_event(client, "checkout.session.completed", session)
    assert (response.status_code, response.content) == (200, b"applied")
    profile.refresh_from_db()
    assert profile.access_level == AccessLevel.SUBSCRIBED
    assert (profile.stripe_customer_id, profile.stripe_subscription_id) == ("cus_new", "sub_1")
    assert profile.subscription_current_period_end == datetime.fromtimestamp(1800000000, tz=UTC)
    assert profile.stripe_plan_key == "pro" and profile.state == "subscribed"
    # Stripe retries deliveries; the same event must be harmless.
    assert post_event(client, "checkout.session.completed", session).content == b"applied"
    assert profile.state_transitions.filter(to_state="subscribed").count() == 1


def test_subscription_lifecycle_updates_access(client, profile, stripe_client):
    profile.stripe_customer_id = "cus_new"
    profile.trial_ends_at = timezone.now() - timedelta(days=1)
    profile.save()

    def state(status, **extra):
        post_event(client, "customer.subscription.updated", subscription(status, **extra))
        profile.refresh_from_db()
        return profile.access_level

    assert state("trialing") == AccessLevel.SUBSCRIBED
    assert state("active", cancel_at_period_end=True) == AccessLevel.SUBSCRIBED
    assert profile.subscription_cancel_at_period_end
    assert state("past_due") == AccessLevel.SUBSCRIBED
    assert state("unpaid") == AccessLevel.EXPIRED
    assert state("active") == AccessLevel.SUBSCRIBED
    post_event(client, "customer.subscription.deleted", subscription("canceled"))
    profile.refresh_from_db()
    assert profile.access_level == AccessLevel.EXPIRED and profile.stripe_plan_key == ""


def test_stale_cancellation_of_replaced_subscription_is_ignored(client, profile, stripe_client):
    profile.stripe_customer_id, profile.stripe_subscription_id = "cus_new", "sub_current"
    profile.subscription_status = "active"
    profile.save()
    post_event(client, "customer.subscription.deleted", subscription("canceled", sub_id="sub_old"))
    profile.refresh_from_db()
    assert (profile.stripe_subscription_id, profile.subscription_status) == ("sub_current", "active")


def test_cancelling_never_removes_founding_access(client, profile, stripe_client):
    profile.is_grandfathered, profile.stripe_customer_id = True, "cus_new"
    profile.save()
    post_event(client, "customer.subscription.deleted", subscription("canceled"))
    profile.refresh_from_db()
    assert profile.is_grandfathered and profile.has_access


def test_unknown_customers_and_event_types_are_acknowledged(client, profile, stripe_client):
    assert post_event(client, "customer.subscription.updated", subscription(customer="cus_other")).content == b"unmatched"
    assert post_event(client, "invoice.paid", {"id": "in_1"}).content == b"ignored"
    assert post_event(client, "checkout.session.completed", {"id": "cs", "mode": "payment"}).content == b"ignored"
    matched = subscription(customer="cus_unseen", metadata={"profile_id": str(profile.pk)})
    assert post_event(client, "customer.subscription.created", matched).content == b"applied"
    profile.refresh_from_db()
    assert profile.stripe_customer_id == "cus_unseen"
