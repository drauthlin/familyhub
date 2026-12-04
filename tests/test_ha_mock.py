from datetime import date, datetime, timedelta

import pytest

from hub.integrations.ha_mock import MockHomeAssistant, load_fixture
from hub.integrations.homeassistant import HomeAssistantError, NewEvent

from .conftest import FROZEN_NOW, NY

WEEK_START = datetime(2026, 11, 30, tzinfo=NY)  # Monday of the frozen week
WEEK_END = WEEK_START + timedelta(days=7)


@pytest.fixture
def ha():
    return MockHomeAssistant(now=lambda: FROZEN_NOW)


def all_ids(ha):
    return [c.entity_id for c in ha.list_calendars()]


def test_three_calendars(ha):
    assert all_ids(ha) == ["calendar.family", "calendar.scott", "calendar.kathleen"]


def test_events_fill_the_current_week(ha):
    events = ha.get_events(all_ids(ha), WEEK_START, WEEK_END)
    assert len(events) == 19
    days_with_events = set()
    for ev in events:
        start = ev.start if ev.all_day else ev.start.astimezone(NY).date()
        days_with_events.add(start.weekday())
    assert days_with_events == set(range(7))


def test_events_follow_the_clock_into_next_week():
    later = FROZEN_NOW + timedelta(days=7)
    ha = MockHomeAssistant(now=lambda: later)
    events = ha.get_events(["calendar.family"], WEEK_END, WEEK_END + timedelta(days=7))
    assert events and all(
        (e.start if e.all_day else e.start.date()) >= date(2026, 12, 7) for e in events
    )


def test_window_and_calendar_filtering(ha):
    wed = datetime(2026, 12, 2, tzinfo=NY)
    events = ha.get_events(["calendar.scott"], wed, wed + timedelta(days=1))
    assert [e.summary for e in events] == ["1:1"]


def test_multi_day_all_day_event_spans_weekend(ha):
    sun = datetime(2026, 12, 6, tzinfo=NY)
    events = ha.get_events(["calendar.kathleen"], sun, sun + timedelta(days=1))
    trip = [e for e in events if "school trip" in e.summary]
    assert len(trip) == 1
    assert trip[0].start == date(2026, 12, 4) and trip[0].end == date(2026, 12, 7)


def test_timed_events_are_timezone_aware(ha):
    for ev in ha.get_events(all_ids(ha), WEEK_START, WEEK_END):
        if not ev.all_day:
            assert ev.start.tzinfo is not None and ev.end > ev.start


def test_create_event_is_visible_and_validated(ha):
    start = datetime(2026, 12, 3, 16, 0, tzinfo=NY)
    ha.create_event("calendar.family", NewEvent("Haircuts", start, start + timedelta(hours=1)))
    events = ha.get_events(["calendar.family"], start, start + timedelta(hours=1))
    assert "Haircuts" in [e.summary for e in events]
    with pytest.raises(HomeAssistantError):
        ha.create_event("calendar.nope", NewEvent("x", start, start))


def test_shopping_list_round_trip(ha):
    items = ha.get_todo_items("todo.shopping_list")
    assert len(items) == 10
    assert sum(i.status == "completed" for i in items) == 2
    ha.add_todo_item("todo.shopping_list", "Oat milk")
    new = ha.get_todo_items("todo.shopping_list")[-1]
    ha.set_todo_status("todo.shopping_list", new.uid, "completed")
    assert ha.get_todo_items("todo.shopping_list")[-1].status == "completed"
    ha.remove_todo_item("todo.shopping_list", new.uid)
    assert len(ha.get_todo_items("todo.shopping_list")) == 10
    ha.remove_completed_todo_items("todo.shopping_list")
    assert all(i.status == "needs_action" for i in ha.get_todo_items("todo.shopping_list"))


def test_weather(ha):
    weather = ha.get_weather("weather.home")
    assert weather.temperature == 41 and weather.unit == "°F"
    assert ha.get_weather("weather.nowhere") is None


def test_offline_mock_raises(ha):
    ha.offline = True
    assert ha.health().ok is False
    with pytest.raises(HomeAssistantError):
        ha.list_calendars()


def test_fixture_people_are_the_household():
    people = load_fixture("people.json")["people"]
    assert [p["name"] for p in people] == [
        "Scott",
        "Kathleen",
        "Aiden",
        "Brian",
        "Tempe",
        "Elias",
        "Mat",
    ]
    colors = [p["color"] for p in people]
    assert len(set(colors)) == 7
    assert sum(p["role"] == "parent" for p in people) == 2


def test_fixture_chores_reference_real_people():
    slugs = {p["slug"] for p in load_fixture("people.json")["people"]}
    for chore in load_fixture("chores.json")["chores"]:
        assert set(chore["assignees"]) <= slugs
        assert chore["points"] > 0
