"""A person picks their own theme from their own view (M16 stage B)."""

import pytest

from hub.audit.models import AuditLog
from hub.profiles.models import Profile

pytestmark = pytest.mark.usefixtures("household", "frozen_now")  # Wed 2026-12-02: winter


def person(slug):
    return Profile.objects.get(slug=slug)


def enter_pin(client, slug, pin="1234"):
    return client.post(f"/kiosk/pin/{slug}", {"pin": pin})


def entries():
    return list(AuditLog.objects.filter(action="profile.theme"))


# --- Access ------------------------------------------------------------------------------


def test_needs_an_open_person_view(client):
    assert client.get("/me/theme")["Location"] == "/"
    assert client.post("/me/theme", {"theme": "autumn"})["Location"] == "/"


def test_needs_an_enrolled_screen(client, settings):
    settings.KIOSK_REQUIRE_DEVICE = True
    assert client.get("/me/theme").status_code == 403


def test_person_view_links_to_the_picker(client):
    enter_pin(client, "brian")
    assert 'href="/me/theme"' in client.get("/me").content.decode()


# --- What each person sees ---------------------------------------------------------------


def test_kids_see_the_short_list(client):
    enter_pin(client, "brian")
    html = client.get("/me/theme").content.decode()
    assert "Same as the house" in html
    assert 'value=""' in html
    for slug in ("default", "winter", "spring", "summer", "autumn"):
        assert f'value="{slug}"' in html
    for slug in ("halloween", "christmas"):
        assert f'value="{slug}"' not in html


def test_parents_see_every_theme(client):
    enter_pin(client, "kathleen")
    html = client.get("/me/theme").content.decode()
    for slug in ("halloween", "christmas", "easter", "thanksgiving"):
        assert f'value="{slug}"' in html


def test_the_current_choice_is_marked(client):
    brian = person("brian")
    brian.theme = "autumn"
    brian.save()
    enter_pin(client, "brian")
    html = client.get("/me/theme").content.decode()
    assert 'value="autumn" checked' in html
    assert 'value="" checked' not in html


# --- Choosing -----------------------------------------------------------------------------


def test_choose_a_theme(client):
    enter_pin(client, "brian")
    r = client.post("/me/theme", {"theme": "autumn"})
    assert r.status_code == 302 and r["Location"] == "/me/theme"
    assert person("brian").theme == "autumn"
    (entry,) = entries()
    assert entry.actor.slug == "brian" and "Autumn" in entry.summary
    assert entry.metadata == {"slug": "autumn"}
    assert entry.source == "kiosk"
    assert 'data-theme="autumn"' in client.get("/me").content.decode()


def test_go_back_to_the_house_theme(client):
    brian = person("brian")
    brian.theme = "autumn"
    brian.save()
    enter_pin(client, "brian")
    client.post("/me/theme", {"theme": ""})
    assert person("brian").theme == ""
    (entry,) = entries()
    assert "household theme" in entry.summary
    assert 'data-theme="winter"' in client.get("/me").content.decode()


def test_choosing_the_same_thing_again_is_not_logged(client):
    enter_pin(client, "brian")
    client.post("/me/theme", {"theme": "autumn"})
    client.post("/me/theme", {"theme": "autumn"})
    assert len(entries()) == 1


def test_parents_can_choose_holiday_themes(client):
    enter_pin(client, "kathleen")
    client.post("/me/theme", {"theme": "halloween"})
    assert person("kathleen").theme == "halloween"


@pytest.mark.parametrize("data", [{"theme": "halloween"}, {"theme": "nope"}, {}])
def test_kids_cannot_pick_what_they_may_not_use(client, data):
    enter_pin(client, "brian")
    r = client.post("/me/theme", data)
    assert r.status_code == 302
    assert person("brian").theme == "" and not entries()


# --- Locked --------------------------------------------------------------------------------


def test_a_locked_kid_sees_why_and_cannot_change_it(client):
    brian = person("brian")
    brian.theme_locked = True
    brian.save()
    enter_pin(client, "brian")
    html = client.get("/me/theme").content.decode()
    assert "Locked by a parent" in html
    assert 'type="radio"' not in html
    client.post("/me/theme", {"theme": "autumn"})
    assert person("brian").theme == "" and not entries()


def test_the_picker_groups_the_themes_in_a_fieldset(client):
    enter_pin(client, "brian")
    html = client.get("/me/theme").content.decode()
    assert html.count("<fieldset") == html.count("</fieldset>") == 1
    assert '<legend class="visually-hidden">Your theme</legend>' in html
    assert html.index("<fieldset") < html.index('type="radio"') < html.index("</fieldset>")


def test_a_parent_with_a_leftover_lock_can_still_choose(client):
    kathleen = person("kathleen")
    kathleen.theme_locked = True  # a kid who was locked, then made a parent in the admin
    kathleen.save()
    enter_pin(client, "kathleen")
    html = client.get("/me/theme").content.decode()
    assert "Locked by a parent" not in html and 'type="radio"' in html
    client.post("/me/theme", {"theme": "halloween"})
    assert person("kathleen").theme == "halloween"
    assert len(entries()) == 1


def test_a_failing_audit_write_rolls_the_choice_back(client, monkeypatch):
    enter_pin(client, "brian")

    def boom(*args, **kwargs):
        raise RuntimeError("audit down")

    monkeypatch.setattr("hub.themes.views.audit.record", boom)
    with pytest.raises(RuntimeError):
        client.post("/me/theme", {"theme": "autumn"})
    assert person("brian").theme == ""
