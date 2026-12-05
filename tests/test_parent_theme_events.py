"""The Events section on the parent Themes page (M16 stage C)."""

from datetime import date

import pytest

from hub.audit.models import AuditLog
from hub.themes.models import ThemeEvent

pytestmark = pytest.mark.usefixtures("household", "frozen_now")  # Wed 2026-12-02

GOOD = {
    "name": "Camp Quest week",
    "starts_on": "2027-07-14",
    "ends_on": "2027-07-20",
    "slug": "summer",
    "repeats_yearly": "on",
}


def enter_pin(client, slug, pin="1234"):
    return client.post(f"/kiosk/pin/{slug}", {"pin": pin})


def actions(name):
    return list(AuditLog.objects.filter(action=name))


def add(client, **changes):
    data = {**GOOD, **changes}
    posted = {key: value for key, value in data.items() if value is not None}
    return client.post("/parent/themes/events/add", posted)


def make(**changes):
    values = {
        "name": "Camp Quest week",
        "starts_on": date(2027, 7, 14),
        "ends_on": date(2027, 7, 20),
        "slug": "summer",
    }
    return ThemeEvent.objects.create(**{**values, **changes})


# --- Access ------------------------------------------------------------------------------


def test_kids_and_visitors_cannot_manage_events(client):
    assert add(client)["Location"].startswith("/account/login")
    enter_pin(client, "brian")
    assert add(client).status_code == 403
    event = make()
    assert client.post(f"/parent/themes/events/{event.pk}/delete").status_code == 403
    assert ThemeEvent.objects.count() == 1
    assert not actions("theme.event_add") and not actions("theme.event_delete")


def test_only_posts_are_accepted(client):
    enter_pin(client, "scott")
    event = make()
    assert client.get("/parent/themes/events/add").status_code == 405
    assert client.get(f"/parent/themes/events/{event.pk}/delete").status_code == 405


# --- The page ----------------------------------------------------------------------------


def test_the_events_section_starts_empty_and_has_a_form(client):
    enter_pin(client, "scott")
    html = client.get("/parent/themes").content.decode()
    assert "Events" in html and "No events yet" in html
    assert 'action="/parent/themes/events/add"' in html
    assert 'name="repeats_yearly" checked' in html  # on by default


def test_events_are_listed_with_dates_theme_and_repeat(client):
    make()
    make(
        name="Spring break",
        starts_on=date(2027, 3, 20),
        ends_on=date(2027, 3, 28),
        slug="spring",
    )
    make(
        name="Move day",
        starts_on=date(2027, 8, 24),
        ends_on=date(2027, 8, 24),
        repeats_yearly=False,
    )
    enter_pin(client, "scott")
    html = client.get("/parent/themes").content.decode()
    assert "Camp Quest week" in html and "Jul 14–20" in html and "every year" in html
    assert "Spring break" in html and "Mar 20–28" in html
    assert "Move day" in html and "Aug 24" in html
    # (the intro note also says "Camp Quest week", so look for the row titles)
    spring, camp, move = (f">{n}<" for n in ("Spring break", "Camp Quest week", "Move day"))
    assert html.index(spring) < html.index(camp) < html.index(move)
    assert html.count("/delete") == 3


# --- Adding ------------------------------------------------------------------------------


def test_add_an_event(client):
    enter_pin(client, "kathleen")
    r = add(client)
    assert r.status_code == 302 and r["Location"] == "/parent/themes"
    event = ThemeEvent.objects.get()
    assert (event.name, event.slug, event.repeats_yearly) == ("Camp Quest week", "summer", True)
    assert (event.starts_on, event.ends_on) == (date(2027, 7, 14), date(2027, 7, 20))
    (entry,) = actions("theme.event_add")
    assert entry.actor.slug == "kathleen"
    assert "Camp Quest week" in entry.summary and "Jul 14–20" in entry.summary
    assert entry.target_id == str(event.pk)
    assert entry.metadata == {
        "slug": "summer",
        "starts_on": "2027-07-14",
        "ends_on": "2027-07-20",
        "repeats_yearly": True,
    }


def test_an_unchecked_repeat_box_means_one_time(client):
    enter_pin(client, "scott")
    add(client, repeats_yearly=None)
    assert ThemeEvent.objects.get().repeats_yearly is False


def test_the_name_is_trimmed(client):
    enter_pin(client, "scott")
    add(client, name="  First day of school  ")
    assert ThemeEvent.objects.get().name == "First day of school"


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"name": ""}, "This field is required."),
        ({"name": "x" * 61}, "at most 60 characters"),
        ({"ends_on": "2027-07-13"}, "The last day can&#x27;t be before the first day."),
        ({"slug": "nope"}, "Select a valid choice."),
        ({"slug": None}, "This field is required."),
        ({"starts_on": "soon"}, "Enter a valid date."),
        ({"ends_on": "2028-07-20"}, "A yearly event can last at most 364 days."),
    ],
)
def test_bad_events_are_refused_and_explained(client, changes, message):
    enter_pin(client, "scott")
    r = add(client, **changes)
    assert r.status_code == 200
    assert message in r.content.decode()
    assert not ThemeEvent.objects.exists() and not actions("theme.event_add")


def test_a_long_one_time_event_is_fine(client):
    enter_pin(client, "scott")
    add(client, ends_on="2028-07-20", repeats_yearly=None)
    assert ThemeEvent.objects.count() == 1


def test_a_refused_form_keeps_what_was_typed(client):
    enter_pin(client, "scott")
    html = add(client, name="Camp", ends_on="2027-07-13").content.decode()
    assert 'value="Camp"' in html and 'value="2027-07-14"' in html


# --- Deleting ----------------------------------------------------------------------------


def test_delete_an_event(client):
    event = make()
    enter_pin(client, "scott")
    r = client.post(f"/parent/themes/events/{event.pk}/delete")
    assert r.status_code == 302 and r["Location"] == "/parent/themes"
    assert not ThemeEvent.objects.exists()
    (entry,) = actions("theme.event_delete")
    assert entry.actor.slug == "scott" and "Camp Quest week" in entry.summary
    assert entry.target_id == str(event.pk)


def test_deleting_a_missing_event_is_a_404(client):
    enter_pin(client, "scott")
    assert client.post("/parent/themes/events/999/delete").status_code == 404
    assert not actions("theme.event_delete")


# --- Effect ------------------------------------------------------------------------------


def test_an_event_today_shows_on_the_screen_and_the_themes_page(client):
    enter_pin(client, "scott")
    add(
        client,
        name="First day of school",
        starts_on="2026-12-02",
        ends_on="2026-12-02",
        slug="easter",
    )
    html = client.get("/parent/themes").content.decode()
    assert "Event: First day of school (Dec 2)" in html
    assert client.get("/kiosk/theme").json() == {"theme": "easter"}
    assert 'data-theme="easter"' in client.get("/").content.decode()


def test_each_delete_button_names_its_event(client):
    make(name="Spring break", starts_on=date(2027, 3, 20), ends_on=date(2027, 3, 27))
    make()
    enter_pin(client, "scott")
    html = client.get("/parent/themes").content.decode()
    assert 'aria-label="Delete Spring break"' in html
    assert 'aria-label="Delete Camp Quest week"' in html
    assert '<span aria-hidden="true">🗑️</span>' in html
