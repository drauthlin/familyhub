from datetime import datetime, timedelta

import pytest

from hub.integrations.ha_mock import MockHomeAssistant
from hub.integrations.homeassistant import CalendarEvent, CalendarInfo
from hub.kiosk.agenda import build_today_agenda, format_time

from .conftest import FROZEN_NOW, NY

pytestmark = pytest.mark.usefixtures("household")


def agenda_at(moment):
    return build_today_agenda(MockHomeAssistant(now=lambda: moment), moment)


def test_wednesday_agenda_all_day_first_then_by_time():
    agenda = agenda_at(FROZEN_NOW)
    assert agenda.error is None
    assert agenda.day == FROZEN_NOW.date()
    assert [i.summary for i in agenda.items] == [
        "Early release from school",
        "Yoga",
        "1:1",
        "Camp Quest board call",
    ]


def test_labels_owners_and_colors():
    items = {i.summary: i for i in agenda_at(FROZEN_NOW).items}
    assert items["Early release from school"].time_label == "All day"
    assert items["Early release from school"].who == "Family"
    assert items["Early release from school"].color == "#475569"
    assert items["Yoga"].time_label == "6:00 AM – 7:00 AM"
    assert items["Yoga"].who == "Kathleen"
    assert items["Yoga"].color == "#7C3AED"
    assert items["1:1"].who == "Scott"
    assert items["Camp Quest board call"].time_label == "7:00 PM – 8:00 PM"


def test_past_and_current_flags():
    items = {i.summary: i for i in agenda_at(FROZEN_NOW).items}  # 10:30 AM
    assert items["Yoga"].is_past and items["1:1"].is_past
    assert not items["Camp Quest board call"].is_past
    assert not any(i.is_now for i in items.values())


def test_name_tag_assigns_kid_color_and_is_stripped():
    monday_430 = datetime(2026, 11, 30, 16, 30, tzinfo=NY)
    dentist = next(i for i in agenda_at(monday_430).items if i.summary == "Dentist")
    assert dentist.who == "Tempe"
    assert dentist.color == "#DB2777"
    assert dentist.is_now
    assert dentist.location == "Main St Dental"


def test_multi_day_event_shows_progress():
    friday = datetime(2026, 12, 4, 9, 0, tzinfo=NY)
    sunday = datetime(2026, 12, 6, 9, 0, tzinfo=NY)
    fri_trip = next(i for i in agenda_at(friday).items if "school trip" in i.summary)
    sun_trip = next(i for i in agenda_at(sunday).items if "school trip" in i.summary)
    assert fri_trip.who == "Mat"
    assert fri_trip.time_label == "All day · day 1 of 3"
    assert sun_trip.time_label == "All day · day 3 of 3"


def test_unknown_tag_is_left_alone():
    class OneEvent(MockHomeAssistant):
        def list_calendars(self):
            return [CalendarInfo("calendar.family", "Family")]

        def get_events(self, calendar_ids, start, end):
            s = FROZEN_NOW + timedelta(hours=1)
            return [CalendarEvent("calendar.family", "Recital [Grandma]", s, s, False)]

    agenda = build_today_agenda(OneEvent(), FROZEN_NOW)
    assert agenda.items[0].summary == "Recital [Grandma]"
    assert agenda.items[0].who == "Family"


def test_overnight_event_labels():
    class Overnight(MockHomeAssistant):
        def list_calendars(self):
            return [CalendarInfo("calendar.scott", "Scott")]

        def get_events(self, calendar_ids, start, end):
            return [
                CalendarEvent(
                    "calendar.scott",
                    "Red-eye flight",
                    datetime(2026, 12, 2, 22, 0, tzinfo=NY),
                    datetime(2026, 12, 3, 6, 0, tzinfo=NY),
                    False,
                ),
                CalendarEvent(
                    "calendar.scott",
                    "On call",
                    datetime(2026, 12, 1, 20, 0, tzinfo=NY),
                    datetime(2026, 12, 2, 8, 0, tzinfo=NY),
                    False,
                ),
            ]

    labels = {i.summary: i.time_label for i in build_today_agenda(Overnight(), FROZEN_NOW).items}
    assert labels == {"Red-eye flight": "From 10:00 PM", "On call": "Until 8:00 AM"}


def test_offline_ha_returns_error_not_exception():
    agenda = build_today_agenda(MockHomeAssistant(offline=True), FROZEN_NOW)
    assert agenda.items == ()
    assert "offline" in agenda.error


@pytest.mark.parametrize(
    ("hour", "minute", "label"),
    [(0, 5, "12:05 AM"), (9, 30, "9:30 AM"), (12, 0, "12:00 PM"), (23, 59, "11:59 PM")],
)
def test_format_time(hour, minute, label):
    assert format_time(datetime(2026, 1, 1, hour, minute, tzinfo=NY)) == label
