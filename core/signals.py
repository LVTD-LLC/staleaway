from urllib.parse import urlsplit

from allauth.account.signals import email_confirmed, user_signed_up
from django.conf import settings
from django.core.exceptions import DisallowedHost
from django.contrib.auth.models import User
from django.db.models.signals import post_save
from django.dispatch import receiver
from django_q.tasks import async_task

from staleaway.utils import get_staleaway_logger
from core.models import EmailPreference, Profile, ProfileStates, Sitemap
from core.tasks import add_email_to_buttondown, queue_activation_event

logger = get_staleaway_logger(__name__)


@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    if created:
        profile = Profile.objects.create(user=instance, experimental_flag=True)
        profile.track_state_change(
            to_state=ProfileStates.SIGNED_UP,
            source="create_user_profile signal",
        )

        EmailPreference.objects.create(profile=profile, email_address=instance.email, enabled=True)

    if instance.id == 1:
        User.objects.filter(id=1).update(is_staff=True, is_superuser=True)


@receiver(email_confirmed)
def add_email_to_buttondown_on_confirm(sender, **kwargs):
    logger.info(
        "Adding new user to buttondown newsletter, on email confirmation",
        kwargs=kwargs,
        sender=sender,
    )
    async_task(add_email_to_buttondown, kwargs["email_address"], tag="user")


@receiver(user_signed_up)
def measure_successful_signup(sender, request, user, **kwargs):
    # Allauth emits this for completed password and social account creation,
    # not failed forms, ordinary logins or email confirmation.
    try:
        hostname = urlsplit("//" + request.get_host()).hostname if request else None
    except (DisallowedHost, ValueError):
        hostname = None
    host = (hostname or "").rstrip(".")
    host_class = "unknown"
    if host and host == urlsplit(settings.SITE_URL).hostname:
        host_class = "canonical"
    elif host and host in settings.LEGACY_HOSTS:
        host_class = "legacy"
    queue_activation_event(user.profile.pk, "user_signed_up", signup_host_class=host_class)


@receiver(user_signed_up)
def email_confirmation_callback(sender, request, user, **kwargs):
    if "sociallogin" in kwargs:
        logger.info(
            "Adding new user to buttondown newsletter on social signup",
            kwargs=kwargs,
            sender=sender,
        )
        email = kwargs["sociallogin"].user.email
        if email:
            async_task(add_email_to_buttondown, email, tag="user")


@receiver(post_save, sender=Sitemap)
def process_sitemap_on_creation(sender, instance, created, **kwargs):
    if created:
        async_task(
            "core.tasks.process_sitemap_pages",
            sitemap_id=instance.id,
            group="Process Sitemap",
        )
