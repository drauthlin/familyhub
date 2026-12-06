"""A parent locks a kid onto the household theme (M16 stage B)."""

import pytest

from hub.audit.models import AuditLog
from hub.profiles.models import Profile

pytestmark = pytest.mark.usefixtures("household", "frozen_now")  # Wed 2026-12-02: winter


def person(slug):
    return Profile.objects.get(slug=slug)


def enter_pin(client, slug, pin="1234"):
    return client.post(f"/kiosk/pin/{slug}", {"pin": pin})


def actions(name):
    return list(AuditLog.objects.filter(action=name))


def test_lock_a_kid(client):
    enter_pin(client, "kathleen")
    r = client.post("/parent/people/brian/theme-lock", {"locked": "1"})
    assert r.status_code == 302 and r["Location"] == "/parent/people"
    assert person("brian").theme_locked is True
    (entry,) = actions("profile.theme_lock")
    assert entry.actor.slug == "kathleen" and "Brian" in entry.summary
    assert entry.target_id == str(person("brian").pk)


def test_unlock_a_kid(client):
    brian = person("brian")
    brian.theme_locked = True
    brian.save()
    enter_pin(client, "scott")
    client.post("/parent/people/brian/theme-lock", {"locked": "0"})
    assert person("brian").theme_locked is False
    assert len(actions("profile.theme_unlock")) == 1


def test_repeating_the_same_lock_is_not_logged_twice(client):
    enter_pin(client, "scott")
    client.post("/parent/people/brian/theme-lock", {"locked": "1"})
    client.post("/parent/people/brian/theme-lock", {"locked": "1"})
    assert len(actions("profile.theme_lock")) == 1


def test_kids_cannot_lock_anyone(client):
    enter_pin(client, "mat")
    r = client.post("/parent/people/brian/theme-lock", {"locked": "1"})
    assert r.status_code == 403
    assert person("brian").theme_locked is False and not actions("profile.theme_lock")


def test_parents_cannot_be_locked(client):
    enter_pin(client, "scott")
    r = client.post("/parent/people/kathleen/theme-lock", {"locked": "1"})
    assert r.status_code == 403
    assert person("kathleen").theme_locked is False


def test_unknown_person_is_a_404(client):
    enter_pin(client, "scott")
    assert client.post("/parent/people/nobody/theme-lock", {"locked": "1"}).status_code == 404


def test_only_posts_are_accepted(client):
    enter_pin(client, "scott")
    assert client.get("/parent/people/brian/theme-lock").status_code == 405


def test_people_page_offers_the_lock_for_kids_only(client):
    brian = person("brian")
    brian.theme_locked = True
    brian.save()
    enter_pin(client, "scott")
    html = client.get("/parent/people").content.decode()
    assert "/parent/people/brian/theme-lock" in html
    assert "Unlock theme" in html and "theme locked" in html
    assert "/parent/people/mat/theme-lock" in html and "Lock theme" in html
    assert "/parent/people/scott/theme-lock" not in html


def test_a_locked_kid_is_back_on_the_house_theme_everywhere(client):
    brian = person("brian")
    brian.theme = "autumn"
    brian.save()
    enter_pin(client, "scott")
    enter_pin(client, "brian")  # replaces the parent session with Brian's view
    assert 'data-theme="autumn"' in client.get("/me").content.decode()  # control: unlocked
    enter_pin(client, "scott")  # the lock needs a parent session
    client.post("/parent/people/brian/theme-lock", {"locked": "1"})
    enter_pin(client, "brian")
    assert 'data-theme="winter"' in client.get("/me").content.decode()
    assert 'data-theme="winter"' in client.get("/week").content.decode()
    assert person("brian").theme == "autumn"  # their choice is kept for when it is unlocked


@pytest.mark.parametrize("data", [{}, {"locked": ""}, {"locked": "yes"}])
def test_a_bad_lock_value_is_a_400_and_changes_nothing(client, data):
    brian = person("brian")
    brian.theme_locked = True
    brian.save()
    enter_pin(client, "scott")
    r = client.post("/parent/people/brian/theme-lock", data)
    assert r.status_code == 400
    assert person("brian").theme_locked is True
    assert not actions("profile.theme_lock") and not actions("profile.theme_unlock")


def test_a_failing_audit_write_rolls_the_lock_back(client, monkeypatch):
    enter_pin(client, "scott")

    def boom(*args, **kwargs):
        raise RuntimeError("audit down")

    monkeypatch.setattr("hub.parents.views.audit.record", boom)
    with pytest.raises(RuntimeError):
        client.post("/parent/people/brian/theme-lock", {"locked": "1"})
    assert person("brian").theme_locked is False
