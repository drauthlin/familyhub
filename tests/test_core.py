import pytest
from django.core.exceptions import ImproperlyConfigured

from config.env import env_bool, env_list
from hub.integrations import homeassistant
from hub.integrations.homeassistant import HomeAssistantAdapter, get_adapter


@pytest.mark.django_db
def test_healthz_reports_db_and_mock_ha(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    body = response.json()
    assert body == {
        "status": "ok",
        "db": True,
        "ha": {"mode": "mock", "ok": True, "detail": "fixture data"},
    }


@pytest.mark.django_db
def test_healthz_never_leaks_token(client, settings):
    settings.HA_TOKEN = "super-secret-token"
    assert b"super-secret-token" not in client.get("/healthz").content


def test_ha_mode_defaults_to_mock(monkeypatch):
    monkeypatch.delenv("HA_MODE", raising=False)
    monkeypatch.setenv("DJANGO_DEBUG", "1")
    import importlib

    import config.settings as settings_module

    reloaded = importlib.reload(settings_module)
    assert reloaded.HA_MODE == "mock"


def test_get_adapter_returns_mock_implementing_interface():
    adapter = get_adapter()
    assert isinstance(adapter, HomeAssistantAdapter)
    assert adapter.health().mode == "mock"
    assert get_adapter() is adapter  # cached


def test_live_mode_not_available_yet(settings):
    settings.HA_MODE = "live"
    homeassistant.reset_adapter()
    with pytest.raises(ImproperlyConfigured, match="milestone 3"):
        get_adapter()


def test_unknown_mode_rejected(settings):
    settings.HA_MODE = "bogus"
    with pytest.raises(ImproperlyConfigured):
        get_adapter()


def test_env_helpers(monkeypatch):
    monkeypatch.setenv("X_BOOL", "Yes")
    monkeypatch.setenv("X_LIST", "a, b,,c")
    assert env_bool("X_BOOL") is True
    assert env_bool("X_MISSING", default=False) is False
    assert env_list("X_LIST", default=[]) == ["a", "b", "c"]
