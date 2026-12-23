"""Stripe subscription for the single Pro plan.

Access rules live on ``Profile`` (``has_access``). This module only moves money-related
state between Stripe and the profile. Founding accounts never need it.
"""

from datetime import UTC, datetime, timedelta

import stripe
from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from core.choices import ProfileStates
from core.models import Profile
from staleaway.utils import get_staleaway_logger

logger = get_staleaway_logger(__name__)

# Stripe rejects a checkout trial that ends less than 48 hours from now.
MIN_CHECKOUT_TRIAL = timedelta(hours=49)

HANDLED_EVENTS = frozenset(
    {
        "checkout.session.completed",
        "customer.subscription.created",
        "customer.subscription.updated",
        "customer.subscription.deleted",
    }
)


class BillingNotConfigured(Exception):
    pass


def billing_enabled() -> bool:
    return bool(settings.STRIPE_SECRET_KEY and settings.STRIPE_PRICE_ID)


def _client() -> stripe.StripeClient:
    if not billing_enabled():
        raise BillingNotConfigured("Stripe is not configured")
    return stripe.StripeClient(settings.STRIPE_SECRET_KEY)


def _absolute(name: str, query: str = "") -> str:
    return settings.SITE_URL.rstrip("/") + reverse(name) + query


def ensure_customer(profile: Profile) -> str:
    if profile.stripe_customer_id:
        return profile.stripe_customer_id
    customer = _client().customers.create(
        params={
            "email": profile.user.email,
            "name": profile.user.get_full_name() or None,
            "metadata": {"profile_id": str(profile.pk)},
        }
    )
    profile.stripe_customer_id = customer.id
    profile.save(update_fields=["stripe_customer_id"])
    return customer.id


def create_checkout_url(profile: Profile) -> str:
    params = {
        "mode": "subscription",
        "customer": ensure_customer(profile),
        "client_reference_id": str(profile.pk),
        "line_items": [{"price": settings.STRIPE_PRICE_ID, "quantity": 1}],
        "allow_promotion_codes": True,
        "success_url": _absolute("billing", "?checkout=success"),
        "cancel_url": _absolute("billing", "?checkout=cancelled"),
        "subscription_data": {"metadata": {"profile_id": str(profile.pk)}},
    }
    # Subscribing early should not cost trial days: billing starts when the trial ends.
    if profile.trial_ends_at and profile.trial_ends_at - timezone.now() >= MIN_CHECKOUT_TRIAL:
        params["subscription_data"]["trial_end"] = int(profile.trial_ends_at.timestamp())
    return _client().checkout.sessions.create(params=params).url


def create_portal_url(profile: Profile) -> str:
    if not profile.stripe_customer_id:
        raise BillingNotConfigured("No Stripe customer for this account")
    session = _client().billing_portal.sessions.create(
        params={"customer": profile.stripe_customer_id, "return_url": _absolute("billing")}
    )
    return session.url


def _get(obj, key, default=None):
    try:
        value = obj[key]
    except (KeyError, TypeError, IndexError):
        return default
    return default if value is None else value


def _period_end(subscription) -> datetime | None:
    """Newer API versions report the period on the subscription item."""
    stamp = _get(subscription, "current_period_end")
    if not stamp:
        items = _get(_get(subscription, "items", {}), "data", [])
        stamp = _get(items[0], "current_period_end") if items else None
    return datetime.fromtimestamp(stamp, tz=UTC) if stamp else None


def _profile_for(customer_id: str | None, metadata) -> Profile | None:
    if customer_id:
        profile = Profile.objects.filter(stripe_customer_id=customer_id).first()
        if profile:
            return profile
    profile_id = _get(metadata or {}, "profile_id")
    if profile_id and str(profile_id).isdigit():
        return Profile.objects.filter(pk=int(profile_id)).first()
    return None


def apply_subscription(profile: Profile, subscription) -> None:
    """Store the subscription Stripe reports. Safe to call repeatedly with the same data."""
    status = _get(subscription, "status", "")
    subscription_id = _get(subscription, "id", "")
    # A stale event for a replaced subscription must not overwrite the current one.
    if (
        profile.stripe_subscription_id
        and subscription_id != profile.stripe_subscription_id
        and status in {"canceled", "incomplete_expired"}
        and profile.has_active_subscription
    ):
        return
    was_paid = profile.has_active_subscription
    profile.stripe_subscription_id = subscription_id
    profile.subscription_status = status
    profile.subscription_current_period_end = _period_end(subscription)
    profile.subscription_cancel_at_period_end = bool(
        _get(subscription, "cancel_at_period_end", False)
    )
    customer_id = _get(subscription, "customer")
    if customer_id and not profile.stripe_customer_id:
        profile.stripe_customer_id = customer_id
    profile.stripe_plan_key = "pro" if profile.has_active_subscription else ""
    profile.save(
        update_fields=[
            "stripe_subscription_id",
            "subscription_status",
            "subscription_current_period_end",
            "subscription_cancel_at_period_end",
            "stripe_customer_id",
            "stripe_plan_key",
        ]
    )
    if profile.has_active_subscription and not was_paid:
        profile.track_state_change(ProfileStates.SUBSCRIBED, source="stripe webhook")
    elif was_paid and not profile.has_active_subscription:
        profile.track_state_change(ProfileStates.CHURNED, source="stripe webhook")
    logger.info("Subscription state stored", profile_id=profile.pk, status=status)


def construct_event(payload: bytes, signature: str):
    if not settings.STRIPE_WEBHOOK_SECRET:
        raise BillingNotConfigured("Stripe webhook secret is not configured")
    return stripe.Webhook.construct_event(payload, signature, settings.STRIPE_WEBHOOK_SECRET)


def handle_event(event) -> str:
    event_type = _get(event, "type", "")
    if event_type not in HANDLED_EVENTS:
        return "ignored"
    obj = event["data"]["object"]
    if event_type == "checkout.session.completed":
        subscription_id = _get(obj, "subscription")
        if _get(obj, "mode") != "subscription" or not subscription_id:
            return "ignored"
        profile = _profile_for(
            _get(obj, "customer"), {"profile_id": _get(obj, "client_reference_id")}
        )
        if not profile:
            logger.warning("Checkout completed for unknown account")
            return "unmatched"
        apply_subscription(profile, _client().subscriptions.retrieve(subscription_id))
        return "applied"
    profile = _profile_for(_get(obj, "customer"), _get(obj, "metadata"))
    if not profile:
        logger.warning("Subscription event for unknown account", event_type=event_type)
        return "unmatched"
    apply_subscription(profile, obj)
    return "applied"
