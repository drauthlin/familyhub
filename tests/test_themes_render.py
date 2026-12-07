"""Themes on the screen: style block, attributes, endpoint, CSS wiring (M16)."""

import re
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from hub.themes import registry
from hub.themes.models import ThemeOverride

from .conftest import NY

pytestmark = pytest.mark.usefixtures("household")

CSS = Path("static/css/kiosk.css").read_text()


def at(monkeypatch, year, month, day, hour=10):
    moment = datetime(year, month, day, hour, 0, tzinfo=NY)
    monkeypatch.setattr("hub.core.clock.now", lambda: moment)


def test_family_view_carries_the_season_theme(client, frozen_now):
    html = client.get("/").content.decode()
    assert '<style id="theme">:root{--bg:#0b1626;' in html
    assert 'data-theme="winter"' in html
    assert 'data-theme-url="/kiosk/theme"' in html
    assert "data-theme-preview-seconds" not in html
    assert '<span class="theme-motif" aria-hidden="true">❄️</span>' in html
    assert html.index('id="theme"') > html.index("kiosk.css")  # overrides the base styles


def test_holiday_theme_on_its_dates(client, monkeypatch):
    at(monkeypatch, 2026, 10, 28)
    html = client.get("/").content.decode()
    assert 'data-theme="halloween"' in html
    assert "--bg:#120a1a" in html
    assert "🎃🦇" in html


def test_default_theme_adds_no_style_block(client, frozen_now, db):
    ThemeOverride.set("default", None, by="Scott")
    html = client.get("/").content.decode()
    assert 'id="theme"' not in html
    assert 'data-theme="default"' in html
    assert "theme-motif" not in html


def test_standalone_pages_are_themed_too(client, frozen_now):
    for path in ("/week", "/lists/shopping", "/lists/notes"):
        html = client.get(path).content.decode()
        assert 'data-theme="winter"' in html, path
        assert '<style id="theme">' in html, path


def test_person_color_is_never_in_the_theme_block(client, frozen_now):
    html = client.get("/").content.decode()
    block = re.search(r'<style id="theme">(.*?)</style>', html).group(1)
    assert "--who" not in block and "--text" not in block and "--warn" not in block


def test_theme_script_is_loaded(client, frozen_now):
    html = client.get("/").content.decode()
    assert "js/theme.js" in html
    assert Path("static/js/theme.js").exists()


# --- /kiosk/theme -----------------------------------------------------------------------


def test_theme_endpoint(client, frozen_now):
    response = client.get("/kiosk/theme")
    assert response.status_code == 200
    assert response.json() == {"theme": "winter"}
    assert "no-store" in response["Cache-Control"]


def test_theme_endpoint_needs_an_enrolled_screen(client, settings):
    settings.KIOSK_REQUIRE_DEVICE = True
    assert client.get("/kiosk/theme").status_code == 403


def test_theme_endpoint_only_gets(client, frozen_now):
    assert client.post("/kiosk/theme").status_code == 405


def test_theme_endpoint_follows_the_override(client, frozen_now, db):
    ThemeOverride.set("easter", None, by="Scott")
    assert client.get("/kiosk/theme").json() == {"theme": "easter"}


def test_preview_sets_the_countdown_attribute(client, frozen_now):
    from hub.themes import resolver

    session = client.session
    resolver.set_preview(type("R", (), {"session": session})(), "christmas")
    session.save()
    html = client.get("/").content.decode()
    assert 'data-theme="christmas"' in html
    assert 'data-theme-preview-seconds="30"' in html


def test_preview_countdown_reaches_the_phone_parent_page(client, frozen_now, django_user_model):
    from hub.profiles.models import Profile

    from .conftest import sign_in

    user = django_user_model.objects.create_user("kathleen", password="x")
    Profile.objects.filter(slug="kathleen").update(user=user)
    sign_in(client, user)
    client.post("/parent/themes", {"action": "preview", "theme": "christmas"})
    html = client.get("/parent/themes").content.decode()
    assert 'class="remote"' in html
    assert 'data-theme-preview-seconds="30"' in html


# --- CSS wiring ---------------------------------------------------------------------------


@pytest.mark.parametrize("hex_color", ["#0f1829", "#1c2942", "#2a3b5c", "#13233d"])
def test_panel_colors_are_variables_not_literals(hex_color):
    # Defined once in :root; every other use goes through the variable so themes reach it.
    assert CSS.count(hex_color) == 1, hex_color


@pytest.mark.parametrize(
    "name", ["--panel-deep", "--panel-press", "--panel-press-2", "--panel-now"]
)
def test_new_variables_have_defaults_in_root(name):
    root = CSS.split("}", 1)[0]
    assert f"{name}:" in root


def test_every_theme_style_block_is_free_of_characters_html_would_escape(client, frozen_now, db):
    for slug in registry.THEMES:
        ThemeOverride.set(slug, None, by="Scott")
        html = client.get("/").content.decode()
        found = re.search(r'<style id="theme">(.*?)</style>', html)
        if slug == "default":
            assert found is None  # no block at all
            continue
        assert found, slug
        assert not set(found.group(1)) & set("&<>\"'"), slug


def test_the_preview_countdown_goes_away_when_the_preview_expires(client, monkeypatch, frozen_now):
    from hub.themes import resolver

    session = client.session
    resolver.set_preview(type("R", (), {"session": session})(), "christmas")
    session.save()
    html = client.get("/").content.decode()
    assert 'data-theme="christmas"' in html and "data-theme-preview-seconds" in html

    later = frozen_now + timedelta(seconds=31)
    monkeypatch.setattr("hub.core.clock.now", lambda: later)
    html = client.get("/").content.decode()
    assert "data-theme-preview-seconds" not in html
    assert 'data-theme="winter"' in html
