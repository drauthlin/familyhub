"""Parent Themes page: set, clear and preview an override (M16)."""

import re
from datetime import date

import pytest

from hub.audit.models import AuditLog
from hub.themes.models import ThemeOverride

pytestmark = pytest.mark.usefixtures("household", "frozen_now")  # frozen at Wed 2026-12-02


def enter_pin(client, slug, pin="1234"):
    return client.post(f"/kiosk/pin/{slug}", {"pin": pin})


def actions(name):
    return list(AuditLog.objects.filter(action=name))


# --- Access ------------------------------------------------------------------------------


def test_themes_page_needs_a_parent(client):
    assert client.get("/parent/themes")["Location"].startswith("/account/login?next=")
    enter_pin(client, "brian")
    assert client.get("/parent/themes").status_code == 403


def test_kid_cannot_change_the_theme(client):
    enter_pin(client, "brian")
    r = client.post("/parent/themes", {"action": "use", "theme": "easter", "duration": "0"})
    assert r.status_code == 403
    assert ThemeOverride.current() is None and not actions("theme.override")


def test_parent_sees_what_is_showing_and_why(client):
    enter_pin(client, "kathleen")
    response = client.get("/parent/themes")
    assert response.status_code == 200
    html = response.content.decode()
    assert "Winter" in html and "Season: Winter" in html
    assert 'href="/parent/themes"' in html  # the tab
    for name in ("Default", "Halloween", "Christmas", "Valentine&#x27;s Day"):
        assert name in html


# --- Use / clear -----------------------------------------------------------------------


def test_use_a_theme_until_cleared(client):
    enter_pin(client, "scott")
    r = client.post("/parent/themes", {"action": "use", "theme": "easter", "duration": "0"})
    assert r.status_code == 302 and r["Location"] == "/parent/themes"
    row = ThemeOverride.current()
    assert (row.slug, row.ends_on, row.set_by) == ("easter", None, "Scott")
    (entry,) = actions("theme.override")
    assert entry.actor.slug == "scott" and "Easter" in entry.summary
    assert entry.metadata == {"slug": "easter", "ends_on": None}
    assert "Manual override (until cleared)" in client.get("/parent/themes").content.decode()


@pytest.mark.parametrize(
    ("days", "last_day"),
    [("1", date(2026, 12, 2)), ("3", date(2026, 12, 4)), ("7", date(2026, 12, 8))],
)
def test_use_a_theme_for_some_days(client, days, last_day):
    enter_pin(client, "scott")
    client.post("/parent/themes", {"action": "use", "theme": "summer", "duration": days})
    assert ThemeOverride.current().ends_on == last_day
    (entry,) = actions("theme.override")
    assert entry.metadata["ends_on"] == last_day.isoformat()


def test_the_override_changes_what_the_kiosk_shows(client):
    enter_pin(client, "scott")
    client.post("/parent/themes", {"action": "use", "theme": "christmas", "duration": "0"})
    assert 'data-theme="christmas"' in client.get("/").content.decode()


@pytest.mark.parametrize(
    "data",
    [
        {"action": "use", "theme": "nope", "duration": "0"},
        {"action": "use", "theme": "easter", "duration": "5"},
        {"action": "use", "theme": "easter"},
        {"action": "use", "theme": "easter", "duration": ""},
        {"action": "use", "duration": "0"},
        {"action": "dance", "theme": "easter", "duration": "0"},
    ],
)
def test_bad_input_changes_nothing(client, data):
    enter_pin(client, "scott")
    r = client.post("/parent/themes", data)
    assert r.status_code in (200, 302)
    assert ThemeOverride.current() is None and not actions("theme.override")


def test_clear_the_override(client):
    ThemeOverride.set("easter", None, by="Scott")
    enter_pin(client, "kathleen")
    client.post("/parent/themes", {"action": "clear"})
    assert ThemeOverride.current() is None
    (entry,) = actions("theme.override_clear")
    assert entry.actor.slug == "kathleen" and "Easter" in entry.summary


def test_clearing_nothing_is_not_logged(client):
    enter_pin(client, "scott")
    client.post("/parent/themes", {"action": "clear"})
    assert not actions("theme.override_clear")


def test_page_offers_clear_only_when_an_override_exists(client):
    enter_pin(client, "scott")
    assert 'value="clear"' not in client.get("/parent/themes").content.decode()
    ThemeOverride.set("easter", None, by="Scott")
    assert 'value="clear"' in client.get("/parent/themes").content.decode()


def test_page_hides_clear_for_an_expired_override_but_clear_still_removes_it(client):
    ThemeOverride.set("easter", date(2026, 12, 1), by="Scott")  # ended yesterday
    enter_pin(client, "scott")
    assert 'value="clear"' not in client.get("/parent/themes").content.decode()
    client.post("/parent/themes", {"action": "clear"})
    assert ThemeOverride.current() is None


# --- Preview ---------------------------------------------------------------------------


def test_preview_themes_this_browser_without_saving_or_logging(client):
    enter_pin(client, "scott")
    r = client.post("/parent/themes", {"action": "preview", "theme": "halloween"})
    assert r.status_code == 302
    html = client.get("/parent/themes").content.decode()
    assert 'data-theme="halloween"' in html
    assert 'data-theme-preview-seconds="30"' in html
    assert ThemeOverride.current() is None
    assert not AuditLog.objects.filter(action__startswith="theme.").exists()


def test_preview_of_an_unknown_theme_is_ignored(client):
    enter_pin(client, "scott")
    client.post("/parent/themes", {"action": "preview", "theme": "nope"})
    assert "data-theme-preview-seconds" not in client.get("/parent/themes").content.decode()


def _boom(*args, **kwargs):
    raise RuntimeError("audit down")


def test_a_failing_audit_write_rolls_back_setting_the_override(client, monkeypatch):
    enter_pin(client, "scott")
    monkeypatch.setattr("hub.parents.views.audit.record", _boom)
    with pytest.raises(RuntimeError):
        client.post("/parent/themes", {"action": "use", "theme": "easter", "duration": "0"})
    assert ThemeOverride.current() is None


def test_a_failing_audit_write_rolls_back_clearing_the_override(client, monkeypatch):
    ThemeOverride.set("easter", None, by="Scott")
    enter_pin(client, "scott")
    monkeypatch.setattr("hub.parents.views.audit.record", _boom)
    with pytest.raises(RuntimeError):
        client.post("/parent/themes", {"action": "clear"})
    assert ThemeOverride.current().slug == "easter"


def test_the_theme_css_has_focus_outlines_and_a_sticky_submit_row():
    from pathlib import Path

    css = Path("static/css/kiosk.css").read_text()
    assert ".theme-choice:has(input:focus-visible)" in css
    assert ".radio-chip:has(input:focus-visible)" in css
    focus = css.split(".theme-choice:has(input:focus-visible)", 1)[1].split("}", 1)[0]
    assert "outline: 4px solid var(--accent)" in focus
    assert re.search(r"\.theme-choice \{ position: relative;", css)
    sticky = css.split(".theme-form .form-actions {", 1)[1].split("}", 1)[0]
    for part in ("position: sticky", "bottom: -28px", "var(--panel)", "var(--panel-edge)"):
        assert part in sticky, part
