"""Parents set birthdays on the People page (M16 stage C)."""

import re
from datetime import date

import pytest

from hub.audit.models import AuditLog
from hub.profiles.models import BIRTHDAY_PLACEHOLDER_YEAR, Profile

pytestmark = pytest.mark.usefixtures("household", "frozen_now")  # Wed 2026-12-02


def person(slug):
    return Profile.objects.get(slug=slug)


def enter_pin(client, slug, pin="1234"):
    return client.post(f"/kiosk/pin/{slug}", {"pin": pin})


def actions(name):
    return list(AuditLog.objects.filter(action=name))


def save(client, slug, birthday, show):
    """`birthday` is "" (none) or "MM-DD"; any year part is ignored by the form."""
    month, _, day = birthday[-5:].partition("-") if birthday else ("", "", "")
    data = {"birth_month": month.lstrip("0"), "birth_day": day.lstrip("0")}
    if show:
        data["show_birthday"] = "on"
    return client.post(f"/parent/people/{slug}/birthday", data)


# --- Access ------------------------------------------------------------------------------


def test_the_page_needs_a_parent(client):
    assert client.get("/parent/people/brian/birthday")["Location"].startswith("/account/login")
    enter_pin(client, "aiden")
    assert client.get("/parent/people/brian/birthday").status_code == 403
    r = save(client, "brian", "12-02", True)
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
    r = save(client, "brian", "12-02", True)
    assert r.status_code == 302 and r["Location"] == "/parent/people"
    brian = person("brian")
    assert (brian.birthday, brian.show_birthday) == (date(2000, 12, 2), True)
    (entry,) = actions("profile.birthday")
    assert entry.actor.slug == "kathleen" and "Brian" in entry.summary
    assert entry.target_id == str(brian.pk)
    assert entry.metadata == {"show": True, "has_birthday": True}


def test_a_birthday_can_be_stored_without_showing_it(client):
    enter_pin(client, "scott")
    save(client, "brian", "12-02", False)
    brian = person("brian")
    assert (brian.birthday, brian.show_birthday) == (date(2000, 12, 2), False)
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
    save(client, "kathleen", "03-04", True)
    assert person("kathleen").show_birthday is True


def test_saving_the_same_values_is_not_logged_again(client):
    enter_pin(client, "scott")
    save(client, "brian", "12-02", True)
    save(client, "brian", "12-02", True)
    assert len(actions("profile.birthday")) == 1


@pytest.mark.parametrize(
    "data",
    [
        {"birth_month": "", "birth_day": "", "show_birthday": "on"},  # greeting on, no date
        {"birth_month": "", "birth_day": "5"},  # a day with no month
        {"birth_month": "6", "birth_day": ""},  # a month with no day
        {"birth_month": "13", "birth_day": "5"},
        {"birth_month": "6", "birth_day": "0"},
        {"birth_month": "6", "birth_day": "32"},
        {"birth_month": "x", "birth_day": "5"},
        {"birth_month": "6", "birth_day": "x"},
        {"birth_month": "2", "birth_day": "30"},
        {"birth_month": "4", "birth_day": "31"},
    ],
)
def test_bad_input_changes_nothing(client, data):
    enter_pin(client, "scott")
    r = client.post("/parent/people/brian/birthday", data)
    assert r.status_code == 200  # the form again, with the error
    assert 'class="field-error"' in r.content.decode()
    brian = person("brian")
    assert (brian.birthday, brian.show_birthday) == (None, False)
    assert not actions("profile.birthday")


def test_the_form_shows_the_current_month_and_day_only(client):
    Profile.objects.filter(slug="brian").update(birthday=date(2000, 12, 2), show_birthday=True)
    enter_pin(client, "scott")
    html = client.get("/parent/people/brian/birthday").content.decode()
    assert '<option value="12" selected>December</option>' in html
    assert '<option value="2" selected>2</option>' in html
    assert "checked" in html
    assert "Only the month and day are kept" in html
    assert not re.search(r"\b(19|20)\d\d\b", html)  # no birth year anywhere on the page


def test_the_form_without_a_birthday_selects_the_blank_options(client):
    enter_pin(client, "scott")
    html = client.get("/parent/people/brian/birthday").content.decode()
    assert html.count("selected") == 2
    assert 'name="birth_month"' in html and 'name="birth_day"' in html
    assert 'type="date"' not in html
    assert html.count("<option") == 1 + 12 + 1 + 31


def test_a_rejected_form_keeps_what_was_chosen(client):
    enter_pin(client, "scott")
    html = save(client, "brian", "02-30", True).content.decode()
    assert '<option value="2" selected>February</option>' in html
    assert '<option value="30" selected>30</option>' in html
    assert "That month does not have a day 30." in html


def test_feb_29_is_accepted_and_stored_in_the_placeholder_leap_year(client):
    enter_pin(client, "scott")
    save(client, "brian", "02-29", True)
    assert person("brian").birthday == date(2000, 2, 29)


def test_month_and_day_are_stored_with_year_2000(client):
    enter_pin(client, "scott")
    save(client, "brian", "12-02", False)
    assert person("brian").birthday == date(BIRTHDAY_PLACEHOLDER_YEAR, 12, 2)
    assert BIRTHDAY_PLACEHOLDER_YEAR == 2000


def test_the_audit_entry_has_no_year_month_or_day(client):
    enter_pin(client, "kathleen")
    save(client, "brian", "12-02", True)
    (entry,) = actions("profile.birthday")
    text = f"{entry.summary} {entry.metadata}"
    assert not re.search(r"\b(19|20)\d\d\b", text)
    assert "December" not in text and "Dec" not in text and "12-02" not in text
    assert entry.metadata == {"show": True, "has_birthday": True}


def test_only_the_month_and_day_matter_on_the_screens(client):
    enter_pin(client, "scott")
    save(client, "brian", "12-02", True)
    year = r"\b(19|20)\d\d\b"
    people = client.get("/parent/people").content.decode()  # before "/" ends the parent session
    family = client.get("/").content.decode()  # the shared screen is always the family view
    assert "Happy birthday Brian" in family
    assert "birthday greeting on" in people
    assert not re.search(year, family)
    assert not re.search(year, people)


def test_a_failing_audit_write_rolls_the_birthday_back(client, monkeypatch):
    enter_pin(client, "scott")

    def boom(*args, **kwargs):
        raise RuntimeError("audit down")

    monkeypatch.setattr("hub.parents.views.audit.record", boom)
    with pytest.raises(RuntimeError):
        save(client, "brian", "12-02", True)
    brian = person("brian")
    assert brian.birthday is None and not brian.show_birthday
