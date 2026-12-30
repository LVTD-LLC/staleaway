from allauth.socialaccount.models import SocialApp
from django.conf import settings

from core.choices import ProfileStates
from staleaway.utils import get_staleaway_logger

logger = get_staleaway_logger(__name__)


def current_state(request):
    if request.user.is_authenticated:
        return {"current_state": request.user.profile.current_state}
    return {"current_state": ProfileStates.STRANGER}


def posthog_api_key(request):
    """Opt public, anonymous HTML into bounded acquisition measurement only.

    Account/review URLs and authenticated pages can contain private identifiers.
    A template choice alone is not a sufficient boundary: accounts share the
    landing layout, and a nonexistent blog slug must not become an event URL.
    """
    from django.urls import reverse

    from core.choices import BlogPostStatus
    from core.models import BlogPost

    config = None
    match = request.resolver_match
    if settings.POSTHOG_API_KEY and not request.user.is_authenticated and match:
        name = match.url_name
        if name in {
            "landing_page",
            "waitlist",
            "pricing",
            "api_docs",
            "blog_posts",
            "uses",
            "tools",
            "content_review_planner",
            "content_inventory_compare",
            "content_inventory",
            "content_audit_template",
            "sitemap_finder",
            "last_updated_checker",
            "website_text_search",
            "for_nonprofits",
            "for_documentation",
            "for_wordpress",
        }:
            path = reverse(name)
        elif name == "blog_post" and BlogPost.objects.filter(
            slug=match.kwargs.get("slug"), status=BlogPostStatus.PUBLISHED
        ).exists():
            path = reverse(name, kwargs={"slug": match.kwargs["slug"]})
        else:
            path = None
        if path:
            config = {
                "api_key": settings.POSTHOG_API_KEY,
                "url": settings.SITE_URL.rstrip("/") + path,
                "signup_path": reverse("waitlist"),
            }
    return {"public_analytics": config}


def available_social_providers(request):
    """
    Checks which social authentication providers are available.
    Returns a list of provider names from either SOCIALACCOUNT_PROVIDERS settings
    or SocialApp database entries, as django-allauth supports both configuration methods.
    """
    available_providers = set()

    configured_providers = getattr(settings, "SOCIALACCOUNT_PROVIDERS", {})

    available_providers.update(configured_providers.keys())

    try:
        social_apps = SocialApp.objects.all()
        for social_app in social_apps:
            available_providers.add(social_app.provider)
    except Exception as e:
        logger.warning("Error retrieving SocialApp entries", error=str(e))

    available_providers_list = sorted(list(available_providers))

    return {
        "available_social_providers": available_providers_list,
        "has_social_providers": len(available_providers_list) > 0,
    }


def seo_site(request):
    """Use the configured origin for public canonical and crawler URLs."""
    return {
        "site_url": settings.SITE_URL.rstrip("/"),
        # One source for the price in public copy and structured data.
        "pro_price": settings.PRO_PRICE_DISPLAY,
        # The landing page embeds the one-field waitlist form outside the form view.
        "waitlist_turnstile_site_key": settings.TURNSTILE_SITE_KEY,
    }


def signup_readiness(request):
    """Offer existing published help on signup without touching auth behavior."""
    match = request.resolver_match
    if not match or match.url_name != "account_signup":
        return {}

    from core.choices import BlogPostStatus
    from core.models import BlogPost

    return {"signup_sitemap_guide": BlogPost.objects.filter(
        slug="find-your-website-sitemap", status=BlogPostStatus.PUBLISHED
    ).first()}


def stale_detection(request):
    """Show the Findings navigation link only to accounts inside the feature's audience."""
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}
    from core.choices import FindingStatus
    from core.features import stale_detection_enabled
    from core.models import Finding

    profile = getattr(user, "profile", None)
    if not stale_detection_enabled(profile):
        return {}
    return {
        "stale_detection_enabled": True,
        "open_findings_count": Finding.objects.filter(
            profile=profile, status=FindingStatus.OPEN
        ).count(),
    }
