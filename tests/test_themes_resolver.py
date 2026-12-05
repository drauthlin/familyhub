"""Override row and theme resolution (M16)."""

import logging
from datetime import date, datetime
from types import SimpleNamespace

import pytest
from django.core.management import call_command

from hub.themes import registry, resolver
from hub.themes.models import ThemeOverride

from .conftest import NY

pytestmark = pytest.mark.django_db

DEC_2 = date(2026, 12, 2)  # winter, no holiday
OCT_28 = date(2026, 10, 28)  # Halloween window


def test_season_is_the_fallback():
    result = resolver.active_theme(DEC_2)
    assert result.theme.slug == "winter"
    assert result.source == "season"
    assert result.reason == "Season: Winter"


def test_holiday_beats_season():
    result = resolver.active_theme(OCT_28)
    assert result.theme.slug == "halloween"
    assert result.source == "holiday"
    assert result.reason == "Holiday: Halloween (Oct 25–31)"


def test_override_beats_holiday():
    ThemeOverride.set("christmas", None, by="Scott")
    result = resolver.active_theme(OCT_28)
    assert result.theme.slug == "christmas"
    assert result.source == "override"
    assert result.reason == "Manual override (until cleared)"


def test_override_with_end_date():
    ThemeOverride.set("summer", date(2026, 10, 30), by="Scott")
    assert resolver.active_theme(date(2026, 10, 30)).theme.slug == "summer"  # last day counts
    assert resolver.active_theme(date(2026, 10, 31)).theme.slug == "halloween"
    result = resolver.active_theme(OCT_28)
    assert result.reason == "Manual override until Oct 30"


def test_override_can_force_the_default_look():
    ThemeOverride.set("default", None, by="Scott")
    assert resolver.active_theme(OCT_28).theme is registry.DEFAULT


def test_unknown_override_slug_is_ignored():
    ThemeOverride.objects.create(pk=1, slug="removed-theme")
    assert resolver.active_theme(OCT_28).theme.slug == "halloween"


def test_set_replaces_and_clear_removes():
    ThemeOverride.set("winter", None, by="Scott")
    ThemeOverride.set("spring", date(2027, 1, 1), by="Kathleen")
    assert ThemeOverride.objects.count() == 1
    row = ThemeOverride.current()
    assert (row.slug, row.ends_on, row.set_by) == ("spring", date(2027, 1, 1), "Kathleen")
    assert ThemeOverride.clear() is True
    assert ThemeOverride.current() is None
    assert ThemeOverride.clear() is False


def test_errors_fall_back_to_default(monkeypatch, caplog):
    def boom(today):
        raise RuntimeError("database is on fire")

    monkeypatch.setattr(resolver, "_resolve", boom)
    with caplog.at_level(logging.WARNING):
        result = resolver.active_theme(DEC_2)
    assert result.theme is registry.DEFAULT
    assert result.source == "default"
    assert "Theme resolution failed" in caplog.text


# --- Preview ---------------------------------------------------------------------------


def make_request():
    return SimpleNamespace(session={})


def test_preview_shows_for_thirty_seconds(monkeypatch, frozen_now):
    request = make_request()
    resolver.set_preview(request, "easter")
    result = resolver.for_request(request)
    assert (result.theme.slug, result.source) == ("easter", "preview")
    assert result.preview_seconds == resolver.PREVIEW_SECONDS == 30

    later = datetime(2026, 12, 2, 10, 30, 12, tzinfo=NY)
    monkeypatch.setattr("hub.core.clock.now", lambda: later)
    assert resolver.for_request(request).preview_seconds == 18

    after = datetime(2026, 12, 2, 10, 30, 31, tzinfo=NY)
    monkeypatch.setattr("hub.core.clock.now", lambda: after)
    result = resolver.for_request(request)
    assert result.theme.slug == "winter" and result.source == "season"
    assert "theme_preview" not in request.session


def test_preview_rejects_unknown_themes():
    with pytest.raises(ValueError, match="nope"):
        resolver.set_preview(make_request(), "nope")


def test_for_request_without_a_session(frozen_now):
    result = resolver.for_request(SimpleNamespace())
    assert result.theme.slug == "winter"


def test_migrations_are_up_to_date():
    # Fails (SystemExit) if a model change has no migration.
    call_command("makemigrations", "--check", "--dry-run", verbosity=0)
