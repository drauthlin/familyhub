"""Parents set birthdays on the People page (M16 stage C)."""

from datetime import date

import pytest

from hub.audit.models import AuditLog
from hub.profiles.models import Profile

pytestmark = pytest.mark.usefixtures("household", "frozen_now")  # Wed 2026-12-02


def person(slug):
    return Profile.objects.get(slug=slug)


def enter_pin(client, slug, pin="1234"):
    return client.post(f"/kiosk/pin/{slug}", {"pin": pin})


def actions(name):
    return list(AuditLog.objects.filter(action=name))


def save(client, slug, birthday, show):
    data = {"birthday": birthday}
    if show:
        data["show_birthday"] = "on"
    return client.post(f"/parent/people/{slug}/birthday", data)


# --- Access ------------------------------------------------------------------------------


def test_the_page_needs_a_parent(client):
    assert client.get("/parent/people/brian/birthday")["Location"].startswith("/account/login")
    enter_pin(client, "aiden")
    assert client.get("/parent/people/brian/birthday").status_code == 403
    r = save(client, "brian", "2014-12-02", True)
    assert r.status_code == 403
    assert person("brian").birthday is None and not actions("profile.birthday")


def test_unknown_person_is_a_404(client):
    enter_pin(client, "scott")
    assert client.get("/parent/people/nobody/birthday").status_code == 404


# --- The People page ---------------------------------------------------------------------


def test_people_page_links_to_everyones_birthday_and_shows_who_is_greeted(client):
    Profile.objects.filter(slug="brian").update(birthday=date(2014, 6, 3), show_birthday=True)
    enter_pin(client, "kathleen")
    html = client.get("/parent/people").content.decode()
    for slug in ("scott", "kathleen", "aiden", "brian", "tempe", "elias", "mat"):
        assert f"/parent/people/{slug}/birthday" in html, slug
    assert html.count("birthday greeting on") == 1
    assert "2014-06-03" not in html and "Jun 3" not in html  # the date itself is not listed


# --- Setting -----------------------------------------------------------------------------


def test_set_a_birthday_and_opt_in(client):
    enter_pin(client, "kathleen")
    r = save(client, "brian", "2014-12-02", True)
    assert r.status_code == 302 and r["Location"] == "/parent/people"
    brian = person("brian")
    assert (brian.birthday, brian.show_birthday) == (date(2014, 12, 2), True)
    (entry,) = actions("profile.birthday")
    assert entry.actor.slug == "kathleen" and "Brian" in entry.summary
    assert entry.target_id == str(brian.pk)
    assert entry.metadata == {"show": True, "has_birthday": True}
    assert "2014" not in entry.summary and "2014" not in str(entry.metadata)  # no date in the log


def test_a_birthday_can_be_stored_without_showing_it(client):
    enter_pin(client, "scott")
    save(client, "brian", "2014-12-02", False)
    brian = person("brian")
    assert (brian.birthday, brian.show_birthday) == (date(2014, 12, 2), False)
    (entry,) = actions("profile.birthday")
    assert entry.metadata == {"show": False, "has_birthday": True}


def test_clearing_a_birthday(client):
    Profile.objects.filter(slug="brian").update(birthday=date(2014, 12, 2), show_birthday=True)
    enter_pin(client, "scott")
    save(client, "brian", "", False)
    brian = person("brian")
    assert (brian.birthday, brian.show_birthday) == (None, False)
    (entry,) = actions("profile.birthday")
    assert "Cleared" in entry.summary


def test_parents_can_have_birthdays_too(client):
    enter_pin(client, "scott")
    save(client, "kathleen", "1980-03-04", True)
    assert person("kathleen").show_birthday is True


def test_saving_the_same_values_is_not_logged_again(client):
    enter_pin(client, "scott")
    save(client, "brian", "2014-12-02", True)
    save(client, "brian", "2014-12-02", True)
    assert len(actions("profile.birthday")) == 1


@pytest.mark.parametrize(
    ("birthday", "show"),
    [
        ("", True),  # greeting on, no date
        ("2026-12-03", False),  # tomorrow
        ("not a date", False),
    ],
)
def test_bad_input_changes_nothing(client, birthday, show):
    enter_pin(client, "scott")
    r = save(client, "brian", birthday, show)
    assert r.status_code == 200  # the form again, with the error
    brian = person("brian")
    assert (brian.birthday, brian.show_birthday) == (None, False)
    assert not actions("profile.birthday")


def test_the_form_shows_the_current_values(client):
    Profile.objects.filter(slug="brian").update(birthday=date(2014, 12, 2), show_birthday=True)
    enter_pin(client, "scott")
    html = client.get("/parent/people/brian/birthday").content.decode()
    assert 'value="2014-12-02"' in html
    assert "checked" in html
    assert "No age is ever shown" in html


def test_a_rejected_form_keeps_what_was_typed(client):
    enter_pin(client, "scott")
    html = save(client, "brian", "2026-12-03", True).content.decode()
    assert 'value="2026-12-03"' in html
    assert "That date is in the future." in html


def test_only_the_month_and_day_matter_on_the_screens(client):
    enter_pin(client, "scott")
    save(client, "brian", "2014-12-02", True)
    html = client.get("/").content.decode()  # the shared screen is always the family view
    assert "Happy birthday Brian" in html and "2014" not in html


def test_a_failing_audit_write_rolls_the_birthday_back(client, monkeypatch):
    enter_pin(client, "scott")

    def boom(*args, **kwargs):
        raise RuntimeError("audit down")

    monkeypatch.setattr("hub.parents.views.audit.record", boom)
    with pytest.raises(RuntimeError):
        save(client, "brian", "2014-12-02", True)
    brian = person("brian")
    assert brian.birthday is None and not brian.show_birthday
