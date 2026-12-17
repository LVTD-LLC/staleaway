from urllib.parse import urlsplit

import requests
from django.conf import settings
from django.forms.utils import ErrorDict


def verified(token, action):
    if not token or len(token) > 2048 or not settings.TURNSTILE_SECRET_KEY:
        return False
    try:
        response = requests.post(
            "https://challenges.cloudflare.com/turnstile/v0/siteverify",
            data={"secret": settings.TURNSTILE_SECRET_KEY, "response": token},
            timeout=5,
            allow_redirects=False,
        )
        response.raise_for_status()
        result = response.json()
    except (requests.RequestException, ValueError):
        return False
    return (
        isinstance(result, dict)
        and result.get("success") is True
        and result.get("hostname") == urlsplit(settings.SITE_URL).hostname
        and result.get("action") == action
    )


class TurnstileMixin:
    @property
    def turnstile_site_key(self):
        return settings.TURNSTILE_SITE_KEY

    def full_clean(self):
        # Gate before allauth checks account existence or authenticates credentials.
        enabled = settings.ENVIRONMENT == "prod" or self.turnstile_site_key or settings.TURNSTILE_SECRET_KEY
        if self.is_bound and enabled and not verified(
            self.data.get("cf-turnstile-response"), self.turnstile_action
        ):
            self._errors = ErrorDict()
            self.cleaned_data = {}
            self.add_error(None, "Please complete the security check and try again. Reload if it does not appear.")
            return
        super().full_clean()
