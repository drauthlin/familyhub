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
    assert kiosk_client.get("/me").status_code == 200  # the PIN really opened a session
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


# --- The shell at / -------------------------------------------------------------


def test_shell_has_four_tabs_that_are_plain_links(kiosk_client):
    html = kiosk_client.get("/").content.decode()
    for name, href in [
        ("home", "/"),
        ("week", "/week"),
        ("shopping", "/lists/shopping"),
        ("notes", "/lists/notes"),
    ]:
        assert f'href="{href}" data-pager-tab="{name}"' in html


def test_home_is_inline_and_the_other_panels_load_lazily(kiosk_client):
    html = kiosk_client.get("/").content.decode()
    assert html.count('data-panel="home"') == 1
    assert "Camp Quest board call" in html  # Home's agenda is rendered inline
    assert "Milk (2 gal)" not in html  # Shopping loads lazily
    for name in ("week", "shopping", "notes"):
        assert f'hx-get="/kiosk/panel/{name}"' in html
    assert html.count('hx-trigger="load, retry"') == 3
    assert html.count("data-slot") == 3


def test_shell_keeps_one_modal_one_night_overlay_and_the_pager_script(kiosk_client):
    html = kiosk_client.get("/").content.decode()
    assert html.count('id="modal"') == 1
    assert html.count("data-night-overlay") == 1
    assert "js/pager.js" in html and "js/night.js" in html and "js/pin.js" in html


def test_shell_carries_idle_and_night_settings(kiosk_client):
    html = kiosk_client.get("/").content.decode()
    assert 'data-pager-idle-seconds="300"' in html
    assert 'data-tz="America/New_York"' in html
    assert "data-night-start=" in html


def test_shell_ends_a_person_session(kiosk_client):
    kiosk_client.post("/kiosk/pin/scott", {"pin": "1234"})
    assert kiosk_client.get("/me").status_code == 200
    kiosk_client.get("/")
    assert kiosk_client.get("/me")["Location"] == "/"


def test_shell_needs_an_enrolled_screen(client, settings):
    settings.KIOSK_REQUIRE_DEVICE = True
    assert client.get("/").status_code == 403


def test_pager_assets_exist():
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent / "static"
    assert "data-pager" in (root / "js" / "pager.js").read_text()
    assert ".pager-tabs" in (root / "css" / "kiosk.css").read_text()


def test_shell_is_never_cached(kiosk_client):
    # Back/forward must hit the server so a stale person session is ended.
    assert "no-store" in kiosk_client.get("/")["Cache-Control"]


def test_lazy_tab_names_match_the_panels():
    from hub.kiosk.pager import PANELS, _tabs

    assert [t["name"] for t in _tabs()[1:]] == list(PANELS)
