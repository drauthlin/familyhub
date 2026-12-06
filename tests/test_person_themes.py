"""Personal themes: resolution and what the kiosk shows (M16 stage B)."""

from datetime import date

import pytest

from hub.kiosk.access import SESSION_LAST_SEEN
from hub.profiles.models import Profile
from hub.themes import registry, resolver
from hub.themes.models import ThemeOverride

from .conftest import FROZEN_NOW

pytestmark = pytest.mark.usefixtures("household", "frozen_now")  # Wed 2026-12-02: winter

DEC_2 = date(2026, 12, 2)


def person(slug):
    return Profile.objects.get(slug=slug)


def pick(profile, slug, locked=False):
    profile.theme = slug
    profile.theme_locked = locked
    profile.save()


def enter_pin(client, slug, pin="1234"):
    return client.post(f"/kiosk/pin/{slug}", {"pin": pin})


# --- Registry ---------------------------------------------------------------------------


def test_kids_choose_from_default_and_seasons_parents_from_everything():
    kid_slugs = [t.slug for t in registry.choices_for(person("brian"))]
    assert kid_slugs == ["default", "winter", "spring", "summer", "autumn"]
    assert [t.slug for t in registry.choices_for(person("kathleen"))] == list(registry.THEMES)


# --- Resolution -------------------------------------------------------------------------


def test_a_chosen_theme_beats_the_household_theme():
    ThemeOverride.set("christmas", None, by="Scott")
    brian = person("brian")
    pick(brian, "autumn")
    result = resolver.active_theme(DEC_2, profile=brian)
    assert result.theme.slug == "autumn"
    assert (result.source, result.reason) == ("person", "Your own theme")
    assert resolver.active_theme(DEC_2).theme.slug == "christmas"  # the house is unchanged


@pytest.mark.parametrize(
    ("slug", "locked"),
    [
        ("", False),  # follows the house
        ("autumn", True),  # a parent locked it
        ("halloween", False),  # kids may not use holiday themes
        ("nope", False),  # no longer in the registry
    ],
)
def test_household_theme_applies_when_no_usable_choice(slug, locked):
    brian = person("brian")
    pick(brian, slug, locked)
    result = resolver.active_theme(DEC_2, profile=brian)
    assert (result.theme.slug, result.source) == ("winter", "season")


def test_a_lock_left_on_a_parent_is_ignored():
    kathleen = person("kathleen")
    pick(kathleen, "halloween", locked=True)  # e.g. a locked kid later made a parent in the admin
    result = resolver.active_theme(DEC_2, profile=kathleen)
    assert (result.theme.slug, result.source) == ("halloween", "person")


def test_a_lock_still_holds_a_kid_on_the_house_theme():
    brian = person("brian")
    pick(brian, "autumn", locked=True)
    assert resolver.personal_theme(brian) is None


def test_parents_may_choose_holiday_themes():
    kathleen = person("kathleen")
    pick(kathleen, "halloween")
    assert resolver.active_theme(DEC_2, profile=kathleen).theme.slug == "halloween"


def test_a_person_can_choose_the_plain_default_look():
    brian = person("brian")
    pick(brian, "default")
    assert resolver.active_theme(DEC_2, profile=brian).theme is registry.DEFAULT


def test_errors_with_a_profile_still_fall_back_to_default(monkeypatch):
    def boom(profile):
        raise RuntimeError("bad profile")

    monkeypatch.setattr(resolver, "personal_theme", boom)
    result = resolver.active_theme(DEC_2, profile=person("brian"))
    assert (result.theme, result.source) == (registry.DEFAULT, "default")


# --- On the kiosk -----------------------------------------------------------------------


def test_person_view_uses_their_theme(client):
    pick(person("brian"), "autumn")
    enter_pin(client, "brian")
    html = client.get("/me").content.decode()
    assert 'data-theme="autumn"' in html
    assert "--bg:#1c0f08" in html


def test_family_view_ignores_personal_themes_and_ends_the_session(client):
    pick(person("brian"), "autumn")
    enter_pin(client, "brian")
    assert 'data-theme="winter"' in client.get("/").content.decode()
    assert 'data-theme="winter"' in client.get("/week").content.decode()  # session is over


def test_standalone_pages_follow_an_open_person_session(client):
    pick(person("brian"), "autumn")
    enter_pin(client, "brian")
    assert 'data-theme="autumn"' in client.get("/week").content.decode()


def test_theme_endpoint_follows_the_person_without_keeping_the_session_alive(client):
    pick(person("brian"), "autumn")
    enter_pin(client, "brian")
    older = FROZEN_NOW.timestamp() - 30  # recent enough to be open, old enough to show a touch
    session = client.session
    session[SESSION_LAST_SEEN] = older
    session.save()
    assert client.get("/kiosk/theme").json() == {"theme": "autumn"}
    assert client.session[SESSION_LAST_SEEN] == older


def test_an_idle_session_gets_the_household_theme(client):
    pick(person("brian"), "autumn")
    enter_pin(client, "brian")
    session = client.session
    session[SESSION_LAST_SEEN] = FROZEN_NOW.timestamp() - 10_000
    session.save()
    assert client.get("/kiosk/theme").json() == {"theme": "winter"}


def test_a_preview_beats_a_personal_theme(client):
    pick(person("kathleen"), "autumn")
    enter_pin(client, "kathleen")
    client.post("/parent/themes", {"action": "preview", "theme": "easter"})
    assert 'data-theme="easter"' in client.get("/me").content.decode()


def test_a_failed_person_lookup_falls_back_to_the_household_theme(client, monkeypatch):
    def boom(request, touch=True):
        raise RuntimeError("session trouble")

    monkeypatch.setattr(resolver, "current_profile", boom)
    assert client.get("/kiosk/theme").json() == {"theme": "winter"}
