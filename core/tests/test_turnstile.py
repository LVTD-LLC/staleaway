from unittest.mock import Mock

import pytest
import requests
from django.urls import reverse

pytestmark = pytest.mark.django_db


@pytest.fixture
def verify(settings, monkeypatch):
    settings.TURNSTILE_SITE_KEY = "widget"
    settings.TURNSTILE_SECRET_KEY = "private-test-value"
    settings.SITE_URL = "https://staleaway.com"
    settings.ACCOUNT_EMAIL_VERIFICATION = "none"
    post = Mock()
    monkeypatch.setattr("core.turnstile.requests.post", post)
    return post


@pytest.mark.parametrize("action", ["login", "signup"])
def test_account_gate(invited_client, django_user_model, verify, action):
    client = invited_client
    url = reverse("account_" + action)
    page = client.get(url).content.decode()
    assert 'data-sitekey="widget"' in page and f'data-action="{action}"' in page
    assert "private-test-value" not in page
    password = "a-long-unusual-test-password-782!"
    if action == "signup":
        data = dict(username="reader", email="reader@example.org", password1=password, password2=password)
    else:
        django_user_model.objects.create_user(username="reader", password=password)
        data = dict(login="reader", password=password)

    def rejected():
        response = client.post(url, data)
        assert response.status_code == 200 and b"Please complete the security check" in response.content
        assert "_auth_user_id" not in client.session
        if action == "signup":
            assert not django_user_model.objects.filter(username="reader").exists()

    rejected()
    data["cf-turnstile-response"] = "x" * 2049
    rejected()
    verify.assert_not_called()
    data["cf-turnstile-response"] = "token"
    valid = dict(success=True, hostname="staleaway.com", action=action)
    for result in [None, dict(valid, success=False), dict(valid, hostname="other.org"), dict(valid, action="other")]:
        verify.return_value.json.return_value = result
        rejected()
    verify.side_effect = requests.Timeout()
    rejected()
    verify.side_effect = None
    verify.return_value.json.return_value = valid
    assert client.post(url, data).status_code == 302
    assert "_auth_user_id" in client.session
    assert verify.call_args.kwargs["data"] == {"secret": "private-test-value", "response": "token"}


def test_waitlist_gate(client, verify):
    from core.models import WaitlistEntry

    url = reverse("waitlist")
    page = client.get(url).content.decode()
    assert 'data-sitekey="widget"' in page and 'data-action="waitlist"' in page
    data = {"email": "reader@example.org"}
    response = client.post(url, data)
    assert response.status_code == 200 and b"Please complete the security check" in response.content
    assert not WaitlistEntry.objects.exists()
    verify.return_value.json.return_value = dict(success=True, hostname="staleaway.com", action="waitlist")
    assert client.post(url, dict(data, **{"cf-turnstile-response": "token"})).status_code == 302
    assert WaitlistEntry.objects.filter(email="reader@example.org").exists()
