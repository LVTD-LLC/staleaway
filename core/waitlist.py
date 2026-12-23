"""Invite-only access: people ask to join, Rasul invites them personally."""

from django.conf import settings
from django.contrib.auth.models import User
from django.core.mail import EmailMessage
from django.utils import timezone

from core.choices import WaitlistStatus
from core.models import WaitlistEntry
from staleaway.utils import get_staleaway_logger

logger = get_staleaway_logger(__name__)

SESSION_KEY = "invite_token"


def join(*, email: str, name: str = "", website: str = "", note: str = "", source: str = ""):
    """Record a request once. Returns (entry, created); entry is None for existing accounts.

    Callers show the same confirmation in every case so the form never reveals
    whether an address already has an account or a pending request.
    """
    email = email.strip().lower()
    if User.objects.filter(email__iexact=email).exists():
        return None, False
    entry, created = WaitlistEntry.objects.get_or_create(
        email=email,
        defaults={
            "name": name.strip()[:120],
            "website": website.strip()[:255],
            "note": note.strip()[:2000],
            "source": source[:64],
        },
    )
    return entry, created


def invited_entry(token: str | None) -> WaitlistEntry | None:
    if not token:
        return None
    return WaitlistEntry.objects.filter(invite_token=token, status=WaitlistStatus.INVITED).first()


def entry_for_request(request) -> WaitlistEntry | None:
    if request is None or not hasattr(request, "session"):
        return None
    return invited_entry(request.session.get(SESSION_KEY))


def send_invite(entry: WaitlistEntry) -> bool:
    """Email the personal invitation link. Re-sending to an invited person is allowed."""
    if entry.status == WaitlistStatus.ACCEPTED:
        return False
    link = settings.SITE_URL.rstrip("/") + entry.get_invite_url()
    greeting = f"Hi {entry.name.split()[0]}," if entry.name.strip() else "Hi,"
    body = (
        f"{greeting}\n\n"
        "Thanks for asking to try Staleaway. Your invitation is ready:\n\n"
        f"{link}\n\n"
        f"The link creates your account and starts a {settings.TRIAL_DAYS}-day free trial. "
        "No card is needed to start. After the trial, Staleaway is "
        f"${settings.PRO_PRICE_DISPLAY} a month.\n\n"
        "First step once you are in: add your sitemap and pick how often you want "
        "pages sent to you for review. If anything is unclear, reply to this email. "
        "It comes straight to me.\n\n"
        "Rasul\n"
    )
    message = EmailMessage(
        subject="Your Staleaway invitation",
        body=body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[entry.email],
        reply_to=[settings.WAITLIST_NOTIFY_EMAIL],
    )
    if message.send() != 1:
        return False
    entry.status = WaitlistStatus.INVITED
    entry.invited_at = timezone.now()
    entry.save(update_fields=["status", "invited_at", "updated_at"])
    logger.info("Waitlist invitation sent", entry_id=entry.pk)
    return True


def mark_accepted(entry: WaitlistEntry, user) -> None:
    entry.status = WaitlistStatus.ACCEPTED
    entry.accepted_at = timezone.now()
    entry.user = user
    entry.save(update_fields=["status", "accepted_at", "user", "updated_at"])
