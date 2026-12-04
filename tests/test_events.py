"""Adding events from the kiosk (milestone 7)."""

from datetime import date, datetime

import pytest

from hub.audit.models import AuditLog
from hub.integrations.homeassistant import HomeAssistantError, get_adapter
from hub.kiosk.events import EventForm, allowed_calendars

from .conftest import FROZEN_NOW, NY

pytestmark = pytest.mark.usefixtures("household", "frozen_now")


def enter_pin(client, slug, pin="1234"):
    return client.post(f"/kiosk/pin/{slug}", {"pin": pin})


def post_event(client, **overrides):
    data = {
        "title": "Soccer practice",
        "calendar": "calendar.family",
        "day": "2026-12-03",
        "start": "16:00",
        "duration": "90",
        "location": "",
    }
    data.update(overrides)
    return client.post("/me/event", {k: v for k, v in data.items() if v is not None})


def created():
    return get_adapter().created_events


# --- Access -------------------------------------------------------------------


def test_needs_a_person_session(client):
    assert client.get("/me/event")["Location"] == "/"
    assert post_event(client)["Location"] == "/"
    assert created() == []


def test_form_renders_for_parent_with_all_calendars(client):
    enter_pin(client, "scott")
    html = client.get("/me/event").content.decode()
    assert "Add an event" in html
    for cal in ("calendar.family", "calendar.scott", "calendar.kathleen"):
        assert f'value="{cal}"' in html
    assert 'name="for_person"' in html


def test_kid_only_sees_family_calendar(client):
    enter_pin(client, "brian")
    html = client.get("/me/event").content.decode()
    assert 'value="calendar.family"' in html
    assert "calendar.scott" not in html and "calendar.kathleen" not in html
    assert 'name="for_person"' not in html


def test_person_view_links_to_add_event(client):
    enter_pin(client, "tempe")
    assert 'href="/me/event"' in client.get("/me").content.decode()


# --- Creating -----------------------------------------------------------------


def test_parent_creates_timed_event(client):
    enter_pin(client, "scott")
    response = post_event(client, calendar="calendar.scott", location="Office")
    assert response.status_code == 302 and response["Location"] == "/week?w=0"
    ((cal, ev),) = created()
    assert cal == "calendar.scott"
    assert ev.summary == "Soccer practice"
    assert ev.start == datetime(2026, 12, 3, 16, 0, tzinfo=NY)
    assert ev.end == datetime(2026, 12, 3, 17, 30, tzinfo=NY)
    assert ev.location == "Office"


def test_parent_can_tag_family_event_for_a_kid(client):
    enter_pin(client, "kathleen")
    post_event(client, title="Piano", for_person="tempe")
    assert created()[0][1].summary == "Piano [Tempe]"


def test_person_tag_ignored_off_the_family_calendar(client):
    enter_pin(client, "kathleen")
    post_event(client, title="Piano", calendar="calendar.kathleen", for_person="tempe")
    assert created()[0][1].summary == "Piano"


def test_kid_event_goes_to_family_calendar_with_their_name(client):
    enter_pin(client, "brian")
    post_event(client, title="Sleepover")
    ((cal, ev),) = created()
    assert cal == "calendar.family" and ev.summary == "Sleepover [Brian]"


def test_kid_cannot_write_to_a_parent_calendar(client):
    enter_pin(client, "brian")
    response = post_event(client, calendar="calendar.scott")
    assert response.status_code == 200
    assert "Select a valid choice" in response.content.decode()
    assert created() == []


def test_all_day_event_uses_dates(client):
    enter_pin(client, "scott")
    post_event(client, title="No school", all_day="on", start=None, duration=None)
    ev = created()[0][1]
    assert ev.start == date(2026, 12, 3) and ev.end == date(2026, 12, 4)


def test_event_shows_on_week_view_with_confirmation(client):
    enter_pin(client, "brian")
    response = post_event(client, title="Sleepover")
    html = client.get(response["Location"]).content.decode()
    assert "Added “Sleepover”" in html
    assert "Sleepover [Brian]" not in html  # tag is stripped for display
    assert "Sleepover" in html


def test_redirects_to_the_events_week(client):
    enter_pin(client, "scott")
    assert post_event(client, day="2026-12-17")["Location"] == "/week?w=2"


def test_creation_is_audited(client):
    enter_pin(client, "brian")
    post_event(client, title="Sleepover")
    entry = AuditLog.objects.get(action="event.create")
    assert entry.actor_label == "Brian"
    assert entry.source == "kiosk"
    assert entry.metadata["calendar"] == "calendar.family"
    assert "Sleepover [Brian]" in entry.summary


# --- Validation -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"title": ""}, "This field is required"),
        ({"title": "x" * 101}, "at most 100"),
        ({"day": "2026-11-01"}, "Pick a date from today"),
        ({"day": "2028-01-01"}, "Pick a date from today"),
        ({"start": ""}, "Pick a start time"),
        ({"start": "03:00"}, "Select a valid choice"),
    ],
)
def test_invalid_input_is_shown_and_nothing_is_written(client, overrides, message):
    enter_pin(client, "scott")
    response = post_event(client, **overrides)
    assert response.status_code == 200
    assert message in response.content.decode()
    assert created() == []
    assert not AuditLog.objects.filter(action="event.create").exists()


def test_ha_failure_keeps_the_form(client, monkeypatch):
    enter_pin(client, "scott")

    def boom(*a, **kw):
        raise HomeAssistantError("down")

    monkeypatch.setattr(get_adapter(), "create_event", boom)
    response = post_event(client, title="Keep me")
    html = response.content.decode()
    assert response.status_code == 200
    assert "save it to the calendar" in html and 'value="Keep me"' in html
    assert not AuditLog.objects.filter(action="event.create").exists()


def test_ha_offline_shows_message(client, monkeypatch):
    enter_pin(client, "scott")
    monkeypatch.setattr(
        get_adapter(), "list_calendars", lambda: (_ for _ in ()).throw(HomeAssistantError("x"))
    )
    html = client.get("/me/event").content.decode()
    assert "calendar is offline" in html


# --- Rules (unit) -----------------------------------------------------------------


def test_allowed_calendars_rules(household):
    cals = get_adapter().list_calendars()
    assert [c.entity_id for c in allowed_calendars(household["mat"], cals)] == ["calendar.family"]
    assert len(allowed_calendars(household["scott"], cals)) == len(cals)


def test_form_defaults_to_own_calendar(household):
    form = EventForm(
        profile=household["kathleen"],
        calendars=get_adapter().list_calendars(),
        today=FROZEN_NOW.date(),
    )
    assert form.fields["calendar"].initial == "calendar.kathleen"
