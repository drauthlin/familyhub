"""The Events section on the parent Themes page (M16 stage C)."""

import re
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
    assert client.get(f"/parent/themes/events/{event.pk}/delete").status_code == 403
    assert ThemeEvent.objects.count() == 1
    assert not actions("theme.event_add") and not actions("theme.event_delete")


def test_only_posts_are_accepted(client):
    enter_pin(client, "scott")
    event = make()
    assert client.get("/parent/themes/events/add").status_code == 405
    assert client.get(f"/parent/themes/events/{event.pk}/delete").status_code == 200
    assert client.put(f"/parent/themes/events/{event.pk}/delete").status_code == 405
    assert ThemeEvent.objects.count() == 1  # a GET only asks; it never deletes


# --- The page ----------------------------------------------------------------------------


def test_the_events_section_starts_empty_and_has_a_form(client):
    enter_pin(client, "scott")
    html = client.get("/parent/themes").content.decode()
    assert "Events" in html and "No events yet" in html
    assert 'action="/parent/themes/events/add"' in html
    assert '<input type="checkbox" name="repeats_yearly" checked>' in html  # on by default


def test_events_are_listed_in_date_order_with_their_dates(client):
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
    assert "Jul 14–20 · every year · Summer theme" in html
    assert "Mar 20–28 · every year · Spring theme" in html
    assert "Aug 24 · 2027 · Summer theme" in html  # one-time: the year, not "every year"
    assert "Aug 24 · every year" not in html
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
        (
            {"ends_on": "2028-07-20"},
            "A yearly event must be shorter than a year (at most 364 days).",
        ),
    ],
)
def test_bad_events_are_refused_and_explained(client, changes, message):
    enter_pin(client, "scott")
    r = add(client, **changes)
    assert r.status_code == 200
    assert message in r.content.decode()
    assert not ThemeEvent.objects.exists() and not actions("theme.event_add")


def test_a_yearly_event_of_364_days_is_accepted_and_365_is_refused(client):
    enter_pin(client, "scott")
    assert add(client, ends_on="2028-07-12").status_code == 302  # 364 days after the start
    assert ThemeEvent.objects.count() == 1
    r = add(client, ends_on="2028-07-13")  # 365 days
    assert r.status_code == 200
    assert "at most 364 days" in r.content.decode()
    assert ThemeEvent.objects.count() == 1


def test_a_long_one_time_event_is_fine(client):
    enter_pin(client, "scott")
    add(client, ends_on="2028-07-20", repeats_yearly=None)
    assert ThemeEvent.objects.count() == 1


def test_a_refused_form_keeps_what_was_typed(client):
    enter_pin(client, "scott")
    html = add(client, name="Camp", ends_on="2027-07-13").content.decode()
    assert 'value="Camp"' in html and 'value="2027-07-14"' in html


# --- Deleting ----------------------------------------------------------------------------


def test_the_delete_button_leads_to_a_confirmation_page(client):
    event = make()
    enter_pin(client, "scott")
    html = client.get("/parent/themes").content.decode()
    assert f'<a class="nav-button" href="/parent/themes/events/{event.pk}/delete"' in html
    assert 'aria-label="Delete Camp Quest week"' in html
    assert f'<form method="post" action="/parent/themes/events/{event.pk}/delete">' not in html


def test_the_confirmation_page_asks_and_does_not_delete(client):
    event = make()
    enter_pin(client, "scott")
    r = client.get(f"/parent/themes/events/{event.pk}/delete")
    assert r.status_code == 200
    html = r.content.decode()
    assert "Delete Camp Quest week?" in html
    assert "Jul 14–20" in html and "Summer" in html
    assert f'<form method="post" action="/parent/themes/events/{event.pk}/delete"' in html
    assert "csrfmiddlewaretoken" in html
    assert "Yes, delete it" in html
    assert '<a class="nav-button" href="/parent/themes">Cancel</a>' in html
    assert ThemeEvent.objects.count() == 1 and not actions("theme.event_delete")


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
    assert client.get("/parent/themes/events/999/delete").status_code == 404
    assert not actions("theme.event_delete")


def test_a_failing_audit_write_keeps_the_event(client, monkeypatch):
    event = make()
    enter_pin(client, "scott")

    def boom(*args, **kwargs):
        raise RuntimeError("audit down")

    monkeypatch.setattr("hub.parents.views.audit.record", boom)
    with pytest.raises(RuntimeError):
        client.post(f"/parent/themes/events/{event.pk}/delete")
    assert ThemeEvent.objects.filter(pk=event.pk).exists()


# --- Past events -------------------------------------------------------------------------


def past_block(html):
    found = re.search(r"<details.*?</details>", html, re.S)
    return found.group(0) if found else ""


def test_a_past_one_time_event_is_listed_only_inside_the_past_events_block(client):
    make(
        name="Move day",
        starts_on=date(2026, 8, 24),
        ends_on=date(2026, 8, 24),
        repeats_yearly=False,
    )
    make(name="Camp Quest week")
    enter_pin(client, "scott")
    html = client.get("/parent/themes").content.decode()
    block = past_block(html)
    assert "Past events (1)" in block and ">Move day<" in block
    assert ">Camp Quest week<" not in block
    assert html.count(">Move day<") == 1 and ">Camp Quest week<" in html
    assert '<details class="past-events">' in html
    assert "<details open" not in html  # closed by default


def test_a_yearly_event_is_never_past(client):
    make(starts_on=date(2020, 7, 14), ends_on=date(2020, 7, 20))  # yearly, started long ago
    enter_pin(client, "scott")
    html = client.get("/parent/themes").content.decode()
    assert "<details" not in html and ">Camp Quest week<" in html


def test_a_one_time_event_ending_today_is_current_and_yesterday_is_past(client):
    make(
        name="Ends today",
        starts_on=date(2026, 11, 30),
        ends_on=date(2026, 12, 2),
        repeats_yearly=False,
    )
    make(
        name="Ended yesterday",
        starts_on=date(2026, 11, 30),
        ends_on=date(2026, 12, 1),
        repeats_yearly=False,
    )
    enter_pin(client, "scott")
    html = client.get("/parent/themes").content.decode()
    block = past_block(html)
    assert ">Ended yesterday<" in block and ">Ends today<" not in block


def test_the_past_events_count_covers_every_past_event(client):
    for day in (1, 2, 3):
        make(
            name=f"Old {day}",
            starts_on=date(2026, 1, day),
            ends_on=date(2026, 1, day),
            repeats_yearly=False,
        )
    enter_pin(client, "scott")
    html = client.get("/parent/themes").content.decode()
    assert "Past events (3)" in html
    assert past_block(html).count("/delete") == 3


def test_with_no_past_events_there_is_no_details_block(client):
    make()
    enter_pin(client, "scott")
    assert "<details" not in client.get("/parent/themes").content.decode()


def test_only_past_events_still_shows_the_empty_note(client):
    make(starts_on=date(2026, 1, 1), ends_on=date(2026, 1, 1), repeats_yearly=False)
    enter_pin(client, "scott")
    html = client.get("/parent/themes").content.decode()
    assert "No current events" in html and "Past events (1)" in html


# --- Accessible groups --------------------------------------------------------------------


def test_the_themes_page_groups_its_radios_in_fieldsets(client):
    enter_pin(client, "scott")
    html = client.get("/parent/themes").content.decode()
    assert html.count("<fieldset") == html.count("</fieldset>") == 3
    assert '<legend class="visually-hidden">Household theme</legend>' in html
    assert '<legend class="field-label">How long?</legend>' in html
    assert '<legend class="field-label">Theme</legend>' in html
    # the legend replaces the old heading text, so it is not there twice
    assert '<p class="field-label">How long?</p>' not in html
    assert '<span class="field-label">Theme</span>' not in html
