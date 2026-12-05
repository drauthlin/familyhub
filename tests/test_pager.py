"""Swipeable kiosk pages (milestone 15): panels, fragment endpoint and pager shell."""

import pytest

from hub.integrations import homeassistant
from hub.integrations.ha_mock import MockHomeAssistant

pytestmark = pytest.mark.usefixtures("household")


@pytest.fixture
def kiosk_client(client, frozen_now):
    return client


@pytest.mark.parametrize("path", ["/week", "/lists/shopping", "/lists/notes"])
def test_standalone_pages_mark_their_home_link(kiosk_client, path):
    html = kiosk_client.get(path).content.decode()
    assert 'class="nav-button home-link"' in html


# --- Fragment endpoint ---------------------------------------------------------


def test_week_panel_is_a_fragment(kiosk_client):
    response = kiosk_client.get("/kiosk/panel/week")
    assert response.status_code == 200
    html = response.content.decode()
    assert "<html" not in html
    assert 'id="week-grid"' in html
    assert "Camp Quest board call" in html


def test_week_panel_honors_the_week_offset(kiosk_client):
    html = kiosk_client.get("/kiosk/panel/week?w=1").content.decode()
    assert "Next week" in html


def test_shopping_panel_is_a_fragment(kiosk_client):
    html = kiosk_client.get("/kiosk/panel/shopping").content.decode()
    assert "<html" not in html
    assert 'id="shopping-list"' in html
    assert "Milk (2 gal)" in html


def test_notes_panel_is_a_fragment(kiosk_client):
    html = kiosk_client.get("/kiosk/panel/notes").content.decode()
    assert "<html" not in html
    assert 'id="notes-board"' in html
    assert "No notes right now." in html


def test_notes_panel_is_read_only_even_after_a_pin(kiosk_client):
    kiosk_client.post("/kiosk/pin/scott", {"pin": "1234"})
    html = kiosk_client.get("/kiosk/panel/notes").content.decode()
    assert "New note from" not in html
    assert "To write a note" in html


@pytest.mark.parametrize("name", ["home", "nope"])
def test_unknown_panels_are_404(kiosk_client, name):
    assert kiosk_client.get(f"/kiosk/panel/{name}").status_code == 404


def test_panels_show_their_offline_fallbacks(kiosk_client, monkeypatch):
    monkeypatch.setattr(homeassistant, "_mock_singleton", MockHomeAssistant(offline=True))
    assert "Calendar is offline" in kiosk_client.get("/kiosk/panel/week").content.decode()
    assert "shopping list is offline" in kiosk_client.get("/kiosk/panel/shopping").content.decode()


@pytest.mark.parametrize("name", ["week", "shopping", "notes"])
def test_panels_need_an_enrolled_screen(client, settings, name):
    settings.KIOSK_REQUIRE_DEVICE = True
    assert client.get(f"/kiosk/panel/{name}").status_code == 403


def test_panel_endpoint_is_get_only(kiosk_client):
    assert kiosk_client.post("/kiosk/panel/week").status_code == 405
