"""Who can use features that are not released to every account yet."""

from django.conf import settings

STALE_DETECTION = "stale_detection"


def stale_detection_enabled(profile) -> bool:
    """Staff preview by default. STALE_DETECTION_AUDIENCE=all releases it to paying accounts.

    This one rule gates the Findings pages, the API and MCP tools, scheduled scans and
    the findings email, so an account outside the audience sees no trace of the feature.
    """
    if profile is None:
        return False
    user = profile.user
    if not user.is_active:
        return False
    if user.is_staff or user.is_superuser:
        return True
    return settings.STALE_DETECTION_AUDIENCE == "all" and profile.has_access


def enabled(feature: str, profile) -> bool:
    if feature == STALE_DETECTION:
        return stale_detection_enabled(profile)
    return False
