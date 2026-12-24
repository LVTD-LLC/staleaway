import pytest
from django.conf import settings


def pytest_configure(config):
    settings.STORAGES["staticfiles"]["BACKEND"] = (
        "django.contrib.staticfiles.storage.StaticFilesStorage"
    )


@pytest.fixture(autouse=True)
def disable_background_tasks(monkeypatch):
    from core import freshness, models, signals, tasks, views

    monkeypatch.setattr(freshness, "async_task", lambda *args, **kwargs: None)
    monkeypatch.setattr(models, "async_task", lambda *args, **kwargs: None)
    monkeypatch.setattr(signals, "async_task", lambda *args, **kwargs: None)
    monkeypatch.setattr(tasks, "async_task", lambda *args, **kwargs: None)
    monkeypatch.setattr(views, "async_task", lambda *args, **kwargs: None)


@pytest.fixture
def user(django_user_model):
    return django_user_model.objects.create_user(
        username="testuser",
        email="testuser@example.com",
        password="password123",
    )


@pytest.fixture
def auth_client(client, user):
    client.force_login(user)
    return client


@pytest.fixture
def profile(user):
    return user.profile


@pytest.fixture
def sync_state_transitions(monkeypatch):
    from core import models
    from core.tasks import track_state_change

    def _sync(task_name, *args, **kwargs):
        if task_name != "core.tasks.track_state_change":
            raise AssertionError(f"Unexpected task: {task_name}")
        allowed_keys = {
            "profile_id",
            "from_state",
            "to_state",
            "metadata",
            "source_function",
        }
        filtered_kwargs = {key: value for key, value in kwargs.items() if key in allowed_keys}
        return track_state_change(**filtered_kwargs)

    monkeypatch.setattr(models, "async_task", _sync)


@pytest.fixture
def invitation(db):
    from core.choices import WaitlistStatus
    from core.models import WaitlistEntry

    return WaitlistEntry.objects.create(
        email="invited@example.org", name="Ada Reader", status=WaitlistStatus.INVITED
    )


@pytest.fixture
def invited_client(client, invitation):
    """A visitor who opened their invitation link and may create an account."""
    assert client.get(invitation.get_invite_url()).status_code == 302
    return client
