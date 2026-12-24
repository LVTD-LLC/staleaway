import json
import xml.etree.ElementTree as ET
import zoneinfo
from datetime import time, timedelta
from urllib.parse import urlparse
from uuid import UUID

import posthog
import requests
from bs4 import BeautifulSoup
from django.conf import settings
from django.db import transaction
from django.db.models import Count
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django_q.tasks import async_task

from staleaway.utils import get_staleaway_logger
from core.models import Profile

logger = get_staleaway_logger(__name__)


def add_email_to_buttondown(email, tag):
    if not settings.BUTTONDOWN_API_KEY:
        return "Buttondown API key not found."

    data = {
        "email_address": str(email),
        "metadata": {"source": tag},
        "tags": [tag],
        "referrer_url": "https://staleaway.com",
        "type": "regular",
    }

    r = requests.post(
        "https://api.buttondown.email/v1/subscribers",
        headers={"Authorization": f"Token {settings.BUTTONDOWN_API_KEY}"},
        json=data,
    )

    return r.json()


def try_create_posthog_alias(profile_id: int, cookies: dict, source_function: str = None) -> str:
    """Compatibility shim for queued jobs; never parse, log or forward cookies."""
    return "Legacy analytics aliasing disabled."


def track_event(
    profile_id: int,
    event_name: str,
    properties: dict,
    source_function: str = None,
    email_sent_id: int = None,
) -> str:
    """Send only verified server outcomes, without legacy private properties.

    Keep the signature for jobs already in the queue. In particular, ignore old
    $set/email/username properties rather than forwarding them after deployment.
    Browser anonymous IDs are deliberately not joined to account identities.
    """
    if not settings.POSTHOG_API_KEY:
        return "PostHog API key not found."
    if event_name not in {"user_signed_up", "first_review_reminder_accepted"}:
        return "Analytics event is not allowlisted."
    profile = Profile.objects.select_related("user").filter(id=profile_id).first()
    if profile is None:
        return "Analytics profile no longer exists."

    occurred_at = profile.user.date_joined
    if event_name == "first_review_reminder_accepted":
        # Existing send history is authoritative. Do not relabel an established
        # account's next reminder as its first just because measurement is new.
        first_send = profile.emails_sent.order_by("created_at", "pk").first()
        if first_send is None or first_send.pk != email_sent_id:
            return "Not the account's first recorded reminder."
        occurred_at = first_send.created_at

    distinct_id = "account_" + salted_hmac(
        "staleaway.analytics.v1", str(profile_id), algorithm="sha256"
    ).hexdigest()
    event_uuid = UUID(
        hex=salted_hmac(
            "staleaway.analytics.event.v1", f"{event_name}:{profile_id}", algorithm="sha256"
        ).hexdigest()[:32],
        version=5,
    )
    signup_properties = {}
    if event_name == "user_signed_up" and isinstance(properties, dict):
        host_class = properties.get("signup_host_class")
        if host_class in ("canonical", "legacy", "unknown"):
            signup_properties["signup_host_class"] = host_class
    result = posthog.capture(
        distinct_id,
        event=event_name,
        timestamp=occurred_at,
        uuid=event_uuid,
        properties={
            **signup_properties,
            "$host": urlparse(settings.SITE_URL).hostname,
            "$process_person_profile": False,
            "$geoip_disable": True,
            "measurement_version": "activation-v1",
            "source": "server",
        },
    )
    if result is not None and result[0] is False:
        raise RuntimeError("Activation analytics enqueue failed.")
    return f"Queued {event_name} for analytics delivery."


def queue_activation_event(
    profile_id: int, event_name: str, email_sent_id: int = None, *, signup_host_class: str = None
):
    """Optional telemetry must not break signup or turn a sent email into a retry."""
    if not settings.POSTHOG_API_KEY:
        return

    def enqueue():
        try:
            async_task(
                "core.tasks.track_event",
                profile_id=profile_id,
                event_name=event_name,
                properties={"signup_host_class": signup_host_class} if signup_host_class else {},
                email_sent_id=email_sent_id,
                group="Track Event",
            )
        except Exception:
            # Do not log queue payloads, request data or the provider exception.
            logger.warning("Activation analytics queue unavailable")

    transaction.on_commit(enqueue)


def track_state_change(
    profile_id: int,
    from_state: str,
    to_state: str,
    metadata: dict = None,
    source_function: str = None,
) -> None:
    from core.models import Profile, ProfileStateTransition

    base_log_data = {
        "profile_id": profile_id,
        "from_state": from_state,
        "to_state": to_state,
        "metadata": metadata,
        "source_function": source_function,
    }

    try:
        profile = Profile.objects.get(id=profile_id)
    except Profile.DoesNotExist:
        logger.error("[TrackStateChange] Profile not found.", **base_log_data)
        return f"Profile with id {profile_id} not found."

    if from_state != to_state:
        logger.info("[TrackStateChange] Tracking state change", **base_log_data)
        ProfileStateTransition.objects.create(
            profile=profile,
            from_state=from_state,
            to_state=to_state,
            backup_profile_id=profile_id,
            metadata=metadata,
        )
        profile.state = to_state
        profile.save(update_fields=["state"])

    return f"Tracked state change from {from_state} to {to_state} for profile {profile_id}"


def process_sitemap_pages(sitemap_id: int, max_sitemaps: int = 100) -> str:  # noqa: C901
    """
    TODO: Refactor this function to reduce complexity.
    Consider extracting helper functions for validation, sitemap fetching, and page creation.
    """
    from core.models import Page, Sitemap

    try:
        sitemap = Sitemap.objects.get(id=sitemap_id)
    except Sitemap.DoesNotExist:
        return f"Sitemap with id {sitemap_id} not found."

    pages_created = 0
    pages_skipped = 0
    sitemaps_processed = 0
    visited_urls = set()

    def fetch_and_parse_sitemap(sitemap_url: str, depth: int = 0) -> tuple[int, int, int]:  # noqa: C901
        nonlocal pages_created, pages_skipped, sitemaps_processed, visited_urls

        if depth > 10:
            logger.warning(
                "Max recursion depth reached",
                sitemap_id=sitemap_id,
                depth=depth,
            )
            return pages_created, pages_skipped, sitemaps_processed

        if sitemaps_processed >= max_sitemaps:
            logger.warning(
                "Max sitemaps limit reached",
                sitemap_id=sitemap_id,
                max_sitemaps=max_sitemaps,
            )
            return pages_created, pages_skipped, sitemaps_processed

        if sitemap_url in visited_urls:
            logger.warning(
                "Circular reference detected",
                sitemap_id=sitemap_id,
            )
            return pages_created, pages_skipped, sitemaps_processed

        visited_urls.add(sitemap_url)

        try:
            response = requests.get(sitemap_url, timeout=30)
            response.raise_for_status()
        except requests.RequestException as e:
            logger.error(
                "Failed to fetch sitemap",
                sitemap_id=sitemap_id,
                error_type=type(e).__name__,
            )
            raise

        try:
            root = ET.fromstring(response.content)
            namespace = {"ns": "http://www.sitemaps.org/schemas/sitemap/0.9"}

            nested_sitemaps = root.findall(".//ns:sitemap/ns:loc", namespace)
            if not nested_sitemaps:
                nested_sitemaps = root.findall(".//sitemap/loc")

            if nested_sitemaps:
                logger.info(
                    "Found nested sitemaps",
                    sitemap_id=sitemap_id,
                    nested_count=len(nested_sitemaps),
                    depth=depth,
                )
                for nested_sitemap_element in nested_sitemaps:
                    nested_url = nested_sitemap_element.text
                    if nested_url:
                        sitemaps_processed += 1
                        fetch_and_parse_sitemap(nested_url, depth + 1)
                return pages_created, pages_skipped, sitemaps_processed

            urls = root.findall(".//ns:url/ns:loc", namespace)
            if not urls:
                urls = root.findall(".//url/loc")

            for url_element in urls:
                url = url_element.text
                if not url:
                    continue

                existing_page = Page.objects.filter(sitemap=sitemap, url=url).first()

                if existing_page:
                    pages_skipped += 1
                    continue

                Page.objects.create(profile=sitemap.profile, sitemap=sitemap, url=url)
                pages_created += 1

            return pages_created, pages_skipped, sitemaps_processed

        except ET.ParseError as e:
            logger.error(
                "Failed to parse sitemap XML",
                sitemap_id=sitemap_id,
                error_type=type(e).__name__,
            )
            raise

    try:
        sitemaps_processed = 1
        fetch_and_parse_sitemap(sitemap.sitemap_url)

        logger.info(
            "Sitemap processing complete",
            sitemap_id=sitemap_id,
            pages_created=pages_created,
            pages_skipped=pages_skipped,
            sitemaps_processed=sitemaps_processed,
        )

        return f"Processed sitemap {sitemap_id}: created {pages_created} pages, skipped {pages_skipped} existing pages, processed {sitemaps_processed} sitemap(s)"  # noqa: E501

    except Exception as e:
        logger.error(
            "Sitemap processing failed",
            sitemap_id=sitemap_id,
            error_type=type(e).__name__,
        )
        return f"Failed to process sitemap {sitemap_id}: {type(e).__name__}"


def fetch_page_metadata(url: str) -> dict:
    try:
        response = requests.get(
            url, timeout=10, headers={"User-Agent": "Mozilla/5.0 (compatible; StaleawayBot/1.0)"}
        )
        response.raise_for_status()

        soup = BeautifulSoup(response.content, "html.parser")

        title = None
        if soup.title and soup.title.string:
            title = soup.title.string.strip()

        og_title = soup.find("meta", property="og:title")
        if og_title and og_title.get("content"):
            title = og_title.get("content").strip()

        description = None
        meta_desc = soup.find("meta", attrs={"name": "description"})
        if meta_desc and meta_desc.get("content"):
            description = meta_desc.get("content").strip()

        og_description = soup.find("meta", property="og:description")
        if og_description and og_description.get("content"):
            description = og_description.get("content").strip()

        author = None
        meta_author = soup.find("meta", attrs={"name": "author"})
        if meta_author and meta_author.get("content"):
            author = meta_author.get("content").strip()

        og_author = soup.find("meta", property="article:author")
        if og_author and og_author.get("content"):
            author = og_author.get("content").strip()

        keywords = None
        meta_keywords = soup.find("meta", attrs={"name": "keywords"})
        if meta_keywords and meta_keywords.get("content"):
            keywords = meta_keywords.get("content").strip()

        og_image = soup.find("meta", property="og:image")
        og_image_url = (
            og_image.get("content").strip() if og_image and og_image.get("content") else None
        )

        og_type = soup.find("meta", property="og:type")
        og_type_value = (
            og_type.get("content").strip() if og_type and og_type.get("content") else None
        )

        twitter_card = soup.find("meta", attrs={"name": "twitter:card"})
        twitter_card_value = (
            twitter_card.get("content").strip()
            if twitter_card and twitter_card.get("content")
            else None
        )

        twitter_title = soup.find("meta", attrs={"name": "twitter:title"})
        twitter_title_value = (
            twitter_title.get("content").strip()
            if twitter_title and twitter_title.get("content")
            else None
        )

        twitter_description = soup.find("meta", attrs={"name": "twitter:description"})
        twitter_description_value = (
            twitter_description.get("content").strip()
            if twitter_description and twitter_description.get("content")
            else None
        )

        twitter_image = soup.find("meta", attrs={"name": "twitter:image"})
        twitter_image_url = (
            twitter_image.get("content").strip()
            if twitter_image and twitter_image.get("content")
            else None
        )

        metadata = {
            "title": title,
            "description": description,
            "author": author,
            "keywords": keywords,
            "og_image": og_image_url,
            "og_type": og_type_value,
            "twitter_card": twitter_card_value,
            "twitter_title": twitter_title_value,
            "twitter_description": twitter_description_value,
            "twitter_image": twitter_image_url,
        }

        logger.info(
            "Page metadata fetched successfully",
            url=url,
            has_title=bool(title),
            has_description=bool(description),
            has_author=bool(author),
            has_keywords=bool(keywords),
            has_og_tags=bool(og_image_url or og_type_value),
            has_twitter_tags=bool(twitter_card_value or twitter_title_value),
        )

        return metadata

    except requests.RequestException as e:
        logger.warning(
            "Failed to fetch page for metadata extraction",
            url=url,
            error=str(e),
        )
        return {}
    except Exception as e:
        logger.warning(
            "Failed to extract page metadata",
            url=url,
            error=str(e),
        )
        return {}


def send_page_email_to_profile(profile_id: int) -> str:
    from django.core.mail import EmailMultiAlternatives
    from django.template.loader import render_to_string
    from django.urls import reverse
    from django.utils.html import strip_tags

    from core.models import EmailPreference, EmailSent, Page, Profile, Sitemap

    try:
        profile = Profile.objects.get(id=profile_id)
    except Profile.DoesNotExist:
        return f"Profile with id {profile_id} not found."

    sitemaps = Sitemap.objects.filter(profile=profile)

    if not sitemaps.exists():
        return f"No sitemaps found for profile {profile_id}."

    sitemaps_with_pages = []
    total_pages_collected = 0

    for sitemap in sitemaps:
        unreviewed_pages = Page.objects.filter(
            sitemap=sitemap, reviewed=False, needs_review=True
        ).order_by("?")[: sitemap.pages_per_review]

        if unreviewed_pages.exists():
            pages_list = []
            for page in unreviewed_pages:
                metadata = fetch_page_metadata(page.url)

                page.title = metadata.get("title")
                page.description = metadata.get("description")
                page.author = metadata.get("author")
                page.keywords = metadata.get("keywords")
                page.og_image = metadata.get("og_image")
                page.og_type = metadata.get("og_type")
                page.twitter_card = metadata.get("twitter_card")
                page.twitter_title = metadata.get("twitter_title")
                page.twitter_description = metadata.get("twitter_description")
                page.twitter_image = metadata.get("twitter_image")

                review_url = f"{settings.SITE_URL}{reverse('review_page_redirect', kwargs={'page_id': page.id})}"  # noqa: E501
                page.review_url = review_url

                parsed_url = urlparse(page.url)
                page.url_path = parsed_url.path or "/"

                pages_list.append(page)

            sitemaps_with_pages.append(
                {"sitemap": sitemap, "pages": pages_list, "pages_count": len(pages_list)}
            )
            total_pages_collected += len(pages_list)

    if not sitemaps_with_pages:
        return f"No unreviewed pages found for profile {profile_id}."

    context = {
        "profile": profile,
        "user": profile.user,
        "sitemaps_with_pages": sitemaps_with_pages,
        "total_sitemaps": len(sitemaps_with_pages),
        "total_pages": total_pages_collected,
        "site_url": settings.SITE_URL.rstrip("/"),
    }

    html_content = render_to_string("emails/page_review.html", context)
    text_content = strip_tags(html_content)

    subject = (
        f"Time to Review {total_pages_collected} Page{'s' if total_pages_collected > 1 else ''}"
    )

    email_preferences = EmailPreference.objects.filter(profile=profile, enabled=True).values_list(
        "email_address", flat=True
    )

    recipient_list = list(email_preferences)

    if not recipient_list:
        recipient_list = [profile.user.email]

    email = EmailMultiAlternatives(
        subject,
        text_content,
        settings.DEFAULT_FROM_EMAIL,
        recipient_list,
    )
    email.attach_alternative(html_content, "text/html")

    try:
        if email.send() != 1:
            return "Email backend did not accept the page review message."
        sent = EmailSent.objects.create(profile=profile)
        queue_activation_event(profile.pk, "first_review_reminder_accepted", sent.pk)
        logger.info(
            "Page review email sent",
            total_sitemaps=len(sitemaps_with_pages),
            total_pages=total_pages_collected,
            recipient_count=len(recipient_list),
        )
        return f"Successfully sent page review email to {len(recipient_list)} address(es) with {total_pages_collected} pages from {len(sitemaps_with_pages)} sitemaps"  # noqa: E501
    except Exception as exc:
        # Provider exceptions can include addresses or message content.
        logger.error("Failed to send or record page review email", error_type=type(exc).__name__)
        return "Failed to send or record page review email."


def schedule_review_emails() -> str:
    from core.models import EmailSent, Profile
    from core.utils import should_send_email_to_profile

    profiles_with_sitemaps = Profile.objects.annotate(sitemap_count=Count("sitemap")).filter(
        sitemap_count__gt=0
    )

    emails_scheduled = 0
    profiles_checked = 0

    for profile in profiles_with_sitemaps.select_related("user"):
        profiles_checked += 1

        # Reminders pause when a trial ends without a subscription and resume on payment.
        if not (profile.has_access or profile.user.is_superuser):
            continue

        try:
            user_timezone = zoneinfo.ZoneInfo(profile.timezone)
        except (zoneinfo.ZoneInfoNotFoundError, ValueError):
            user_timezone = zoneinfo.ZoneInfo("UTC")
            logger.warning("Invalid reminder timezone, using UTC")

        current_time_in_user_tz = timezone.now().astimezone(user_timezone)

        preferred_email_time = profile.preferred_email_time or time(9, 0)

        last_email = EmailSent.objects.filter(profile=profile).order_by("-created_at").first()
        last_email_time = last_email.created_at.astimezone(user_timezone) if last_email else None

        if not should_send_email_to_profile(profile, last_email_time, current_time_in_user_tz):
            continue

        current_time_only = current_time_in_user_tz.time()
        time_diff = abs(
            (current_time_only.hour * 60 + current_time_only.minute)
            - (preferred_email_time.hour * 60 + preferred_email_time.minute)
        )

        if time_diff <= 5:
            async_task(
                "core.tasks.send_page_email_to_profile",
                profile_id=profile.id,
                group="Email Scheduling",
            )
            emails_scheduled += 1

    return f"Checked {profiles_checked} profiles, scheduled {emails_scheduled} emails"


def reparse_sitemap(sitemap_id: int) -> str:
    from core.models import Page, Sitemap
    from core.utils import extract_urls_from_sitemap

    try:
        sitemap = Sitemap.objects.get(id=sitemap_id)
    except Sitemap.DoesNotExist:
        return f"Sitemap with id {sitemap_id} not found."

    sitemap_url = sitemap.sitemap_url

    logger.info(
        "Starting sitemap reparse",
        sitemap_id=sitemap_id,
    )

    try:
        response = requests.get(sitemap_url, timeout=30)
        response.raise_for_status()
    except requests.RequestException as e:
        logger.warning(
            "Sitemap no longer accessible, marking as inactive",
            sitemap_id=sitemap_id,
            error_type=type(e).__name__,
        )
        sitemap.is_active = False
        sitemap.save(update_fields=["is_active"])
        return f"Sitemap {sitemap_id} marked as inactive (not accessible)"

    existing_page_urls = set(Page.objects.filter(sitemap=sitemap).values_list("url", flat=True))

    try:
        found_urls = extract_urls_from_sitemap(response.content, sitemap_id=sitemap_id)

        new_urls = found_urls - existing_page_urls
        new_pages_found = 0
        if new_urls:
            for url in new_urls:
                Page.objects.create(profile=sitemap.profile, sitemap=sitemap, url=url)
                new_pages_found += 1

        removed_urls = existing_page_urls - found_urls
        if removed_urls:
            pages_to_mark = Page.objects.filter(sitemap=sitemap, url__in=removed_urls)
            pages_to_mark.update(is_active=False)
            logger.info(
                "Pages no longer in sitemap marked as inactive",
                sitemap_id=sitemap_id,
                removed_count=len(removed_urls),
            )

        still_active_urls = existing_page_urls & found_urls
        if still_active_urls:
            pages_to_reactivate = Page.objects.filter(
                sitemap=sitemap, url__in=still_active_urls, is_active=False
            )
            reactivated_count = pages_to_reactivate.count()
            if reactivated_count > 0:
                pages_to_reactivate.update(is_active=True)
                logger.info(
                    "Pages reactivated (were previously marked inactive)",
                    sitemap_id=sitemap_id,
                    reactivated_count=reactivated_count,
                )

        logger.info(
            "Sitemap reparsed successfully",
            sitemap_id=sitemap_id,
            new_pages=new_pages_found,
            removed_pages=len(removed_urls),
        )

        return (
            f"Reparsed sitemap {sitemap_id}: "
            f"found {new_pages_found} new pages, "
            f"marked {len(removed_urls)} pages as inactive"
        )

    except Exception as e:
        logger.error(
            "Failed to reparse sitemap",
            sitemap_id=sitemap_id,
            error_type=type(e).__name__,
        )
        return f"Failed to reparse sitemap {sitemap_id}: {type(e).__name__}"


def schedule_sitemap_reparse() -> str:
    from core.models import Sitemap

    all_sitemaps = Sitemap.objects.filter(is_active=True)

    total_sitemaps = all_sitemaps.count()
    tasks_scheduled = 0

    logger.info(
        "Starting to schedule sitemap reparse tasks",
        total_sitemaps=total_sitemaps,
    )

    for sitemap in all_sitemaps:
        async_task(
            "core.tasks.reparse_sitemap",
            sitemap_id=sitemap.id,
            group="Sitemap Reparse",
        )
        tasks_scheduled += 1

        logger.info(
            "Scheduled reparse task for sitemap",
            sitemap_id=sitemap.id,
            sitemap_url=sitemap.sitemap_url,
        )

    logger.info(
        "Finished scheduling sitemap reparse tasks",
        total_sitemaps=total_sitemaps,
        tasks_scheduled=tasks_scheduled,
    )

    return f"Scheduled {tasks_scheduled} sitemap reparse tasks"


def notify_waitlist_signup(entry_id: int) -> str:
    """Tell Rasul about a new access request by email and, if configured, Apprise."""
    import requests
    from django.core.mail import EmailMessage

    from core.models import WaitlistEntry

    entry = WaitlistEntry.objects.filter(pk=entry_id).first()
    if not entry:
        return f"Waitlist entry {entry_id} not found."

    lines = [f"Email: {entry.email}"]
    if entry.name:
        lines.append(f"Name: {entry.name}")
    if entry.website:
        lines.append(f"Website: {entry.website}")
    if entry.note:
        lines.append(f"Wants to keep current: {entry.note}")
    if entry.source:
        lines.append(f"Came from: {entry.source}")
    admin_url = f"{settings.SITE_URL.rstrip('/')}/admin/core/waitlistentry/{entry.pk}/change/"
    body = "\n".join(lines)

    delivered = []
    message = EmailMessage(
        subject=f"Staleaway waitlist: {entry.email}",
        body=f"{body}\n\nReply to this email to answer them directly.\nInvite: {admin_url}\n",
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[settings.WAITLIST_NOTIFY_EMAIL],
        reply_to=[entry.email],
    )
    try:
        if message.send() == 1:
            delivered.append("email")
    except Exception as exc:
        logger.error("Waitlist notification email failed", error_type=type(exc).__name__)

    if settings.APPRISE_NOTIFY_URL:
        try:
            response = requests.post(
                settings.APPRISE_NOTIFY_URL,
                json={
                    "title": "New Staleaway waitlist request",
                    "body": f"{body}\n{admin_url}",
                    "type": "info",
                },
                # The first call after Apprise has been idle can take over ten seconds.
                timeout=30,
            )
            response.raise_for_status()
            delivered.append("apprise")
        except requests.RequestException as exc:
            logger.error("Waitlist Apprise notification failed", error_type=type(exc).__name__)

    return f"Waitlist notification delivered via: {', '.join(delivered) or 'nothing'}"


TRIAL_ENDING_WINDOW = timedelta(hours=48)
TRIAL_ENDED_WINDOW = timedelta(days=3)


def _trial_notice(profile, ended: bool) -> tuple[str, str]:
    from core.models import Page

    name = profile.user.first_name.strip()
    greeting = f"Hi {name}," if name else "Hi,"
    billing_url = settings.SITE_URL.rstrip("/") + "/billing"
    price = settings.PRO_PRICE_DISPLAY
    tracked = Page.objects.filter(profile=profile, needs_review=True).count()
    reviewed = Page.objects.filter(profile=profile, needs_review=True, reviewed=True).count()
    if tracked:
        progress = (
            f"So far Staleaway is tracking {tracked} page{'s' if tracked != 1 else ''} for you "
            f"and you have reviewed {reviewed}.\n\n"
        )
    else:
        progress = (
            "You have not added a sitemap yet. If setup got in the way, reply and tell me "
            "where. I read every reply.\n\n"
        )
    if ended:
        subject = "Your Staleaway trial has ended"
        body = (
            f"{greeting}\n\n"
            "Your free trial ended, so review emails are paused. Nothing was deleted: your "
            "sitemaps, pages and settings are saved.\n\n"
            f"{progress}"
            f"To pick up where you left off, subscribe for ${price} a month:\n{billing_url}\n\n"
            "If Staleaway was not useful, I would like to know why. Reply to this email.\n\n"
            "Rasul\n"
        )
    else:
        when = profile.trial_ends_at.strftime("%A, %B %-d")
        subject = "Your Staleaway trial ends in 2 days"
        body = (
            f"{greeting}\n\n"
            f"Your free trial ends on {when}. After that, review emails pause until you "
            "subscribe. Your sitemaps and settings stay saved either way.\n\n"
            f"{progress}"
            f"Staleaway is ${price} a month and you can cancel any time:\n{billing_url}\n\n"
            "Questions, or something not working? Reply to this email. It comes straight to me.\n\n"
            "Rasul\n"
        )
    return subject, body


def send_trial_notices() -> str:
    """Email people once shortly before their trial ends and once after it has ended."""
    from django.core.mail import EmailMessage

    from core.models import Profile

    now = timezone.now()
    unpaid = Profile.objects.filter(is_grandfathered=False, user__is_active=True).exclude(
        subscription_status__in=Profile.PAID_STATUSES
    )
    batches = [
        (
            False,
            "trial_ending_notice_sent_at",
            unpaid.filter(trial_ends_at__gt=now, trial_ends_at__lte=now + TRIAL_ENDING_WINDOW),
        ),
        (
            True,
            "trial_ended_notice_sent_at",
            unpaid.filter(trial_ends_at__lte=now, trial_ends_at__gt=now - TRIAL_ENDED_WINDOW),
        ),
    ]
    sent = {False: 0, True: 0}
    for ended, field, queryset in batches:
        for profile in queryset.filter(**{f"{field}__isnull": True}).select_related("user"):
            # Claim the row first so overlapping workers cannot both send.
            claimed = Profile.objects.filter(pk=profile.pk, **{f"{field}__isnull": True}).update(
                **{field: now}
            )
            if not claimed or not profile.user.email:
                continue
            subject, body = _trial_notice(profile, ended)
            message = EmailMessage(
                subject=subject,
                body=body,
                from_email=settings.DEFAULT_FROM_EMAIL,
                to=[profile.user.email],
                reply_to=[settings.WAITLIST_NOTIFY_EMAIL],
            )
            try:
                delivered = message.send() == 1
            except Exception as exc:
                delivered = False
                logger.error("Trial notice failed", error_type=type(exc).__name__)
            if delivered:
                sent[ended] += 1
            else:
                # Release the claim so the next run retries.
                Profile.objects.filter(pk=profile.pk).update(**{field: None})
    return f"Trial notices sent: {sent[False]} ending, {sent[True]} ended"


def run_freshness_scan_step(scan_id: int, step: int) -> str:
    from core import freshness

    return freshness.run_step(scan_id, step)


FRESHNESS_SCANS_PER_RUN = 5


def schedule_freshness_scans() -> str:
    """Start the weekly stale content scan for sitemaps that are due.

    Only accounts inside the feature's audience are considered, so while the feature is a
    staff preview no other account is scanned or emailed.
    """
    from django.contrib.auth.models import User
    from django.db.models import Q

    from core import freshness, freshness_llm
    from core.choices import ScanStatus, ScanTrigger
    from core.features import stale_detection_enabled
    from core.models import FreshnessScan, Sitemap

    if not freshness_llm.configured():
        return "Stale content detection is not configured."
    users = User.objects.filter(is_active=True)
    if settings.STALE_DETECTION_AUDIENCE != "all":
        users = users.filter(Q(is_staff=True) | Q(is_superuser=True))
    now = timezone.now()
    due_before = now - timedelta(days=settings.STALE_DETECTION_RESCAN_DAYS)
    started = 0
    sitemaps = (
        Sitemap.objects.filter(profile__user__in=users, is_active=True)
        .select_related("profile__user")
        .order_by("pk")
    )
    for sitemap in sitemaps:
        if started >= FRESHNESS_SCANS_PER_RUN:
            break
        if not stale_detection_enabled(sitemap.profile):
            continue
        scans = FreshnessScan.objects.filter(sitemap=sitemap)
        if scans.filter(status=ScanStatus.SUCCEEDED, created_at__gte=due_before).exists():
            continue
        # A failed scan is retried on a later day, not on every run.
        if scans.filter(created_at__gte=now - timedelta(hours=20)).exists():
            continue
        try:
            freshness.start_scan(sitemap, ScanTrigger.SCHEDULED)
            started += 1
        except freshness.ScanNotStarted:
            continue
    return f"Started {started} freshness scan(s)."


def send_findings_email(scan_id: int) -> str:
    """Email the new findings of one scheduled scan to the account's review recipients."""
    from django.core.mail import EmailMultiAlternatives
    from django.template.loader import render_to_string
    from django.utils.html import strip_tags

    from core.choices import FindingStatus
    from core.features import stale_detection_enabled
    from core.models import EmailPreference, Finding, FreshnessScan

    scan = (
        FreshnessScan.objects.select_related("profile__user", "sitemap").filter(pk=scan_id).first()
    )
    if not scan or scan.email_sent_at:
        return "Nothing to send."
    profile = scan.profile
    if not stale_detection_enabled(profile):
        return "Stale content detection is not available to this account."
    findings = list(
        Finding.objects.filter(scan=scan, status=FindingStatus.OPEN).select_related("page")
    )
    if not findings:
        return "No open findings to send."
    order = {"high": 0, "medium": 1, "low": 2}
    findings.sort(key=lambda finding: (order.get(finding.severity, 1), finding.pk))
    for finding in findings:
        finding.url_path = urlparse(finding.page.url).path or "/"
    site_url = settings.SITE_URL.rstrip("/")
    total = len(findings)
    context = {
        "user": profile.user,
        "scan": scan,
        "findings": findings[:10],
        "more": max(0, total - 10),
        "total": total,
        "pages_affected": len({finding.page_id for finding in findings}),
        "host": urlparse(scan.sitemap.sitemap_url).netloc,
        "review_url": f"{site_url}/findings?sitemap={scan.sitemap_id}",
        "site_url": site_url,
    }
    html_content = render_to_string("emails/findings.html", context)
    subject = (
        f"{total} possibly outdated fact{'s' if total != 1 else ''} on {context['host']}"
    )
    recipients = list(
        EmailPreference.objects.filter(profile=profile, enabled=True).values_list(
            "email_address", flat=True
        )
    ) or [profile.user.email]
    email = EmailMultiAlternatives(
        subject, strip_tags(html_content), settings.DEFAULT_FROM_EMAIL, recipients
    )
    email.attach_alternative(html_content, "text/html")
    try:
        if email.send() != 1:
            return "Email backend did not accept the findings message."
    except Exception as exc:
        logger.error("Failed to send findings email", error_type=type(exc).__name__)
        return "Failed to send findings email."
    scan.email_sent_at = timezone.now()
    scan.save(update_fields=["email_sent_at", "updated_at"])
    logger.info("Findings email sent", scan_id=scan.pk, findings=total)
    return f"Sent {total} finding(s) to {len(recipients)} address(es)."
