from datetime import date, datetime

import pytest

from hub.integrations import homeassistant
from hub.integrations.ha_mock import MockHomeAssistant
from hub.kiosk.week import build_week, clamp_offset, week_start_for

from .conftest import FROZEN_NOW, NY

pytestmark = pytest.mark.usefixtures("household")


def week_at(moment=FROZEN_NOW, offset=0, starts_on="sunday"):
    return build_week(MockHomeAssistant(now=lambda: moment), moment, offset, starts_on)


def summaries(day):
    return [i.summary for i in day.items]


# --- Week math -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("day", "starts_on", "expected"),
    [
        (date(2026, 12, 2), "sunday", date(2026, 11, 29)),  # Wed
        (date(2026, 11, 29), "sunday", date(2026, 11, 29)),  # Sun itself
        (date(2026, 12, 5), "sunday", date(2026, 11, 29)),  # Sat
        (date(2026, 12, 2), "monday", date(2026, 11, 30)),
        (date(2026, 12, 6), "monday", date(2026, 11, 30)),  # Sun ends a Mon week
    ],
)
def test_week_start(day, starts_on, expected):
    assert week_start_for(day, starts_on) == expected


@pytest.mark.parametrize(
    ("raw", "expected"), [("1", 1), ("-3", -3), ("999", 52), ("-999", -52), ("x", 0), (None, 0)]
)
def test_offset_is_clamped(raw, expected):
    assert clamp_offset(raw) == expected


def test_labels():
    assert week_at().label == "Nov 29 – Dec 5"
    assert week_at(offset=1).label == "Dec 6 – 12"
    assert week_at(offset=4).label == "Dec 27 – Jan 2, 2027"


# --- Contents ------------------------------------------------------------------


def test_sunday_week_places_events_on_their_days():
    week = week_at()
    assert [d.date for d in week.days][0] == date(2026, 11, 29)
    by_day = {d.date: d for d in week.days}
    # Sunday Nov 29 comes from the previous fixture week, trip included.
    assert summaries(by_day[date(2026, 11, 29)]) == [
        "Mat's school trip",
        "Dinner at grandparents'",
    ]
    assert summaries(by_day[date(2026, 11, 30)]) == [
        "Architecture review",
        "Dentist",
        "PTA meeting",
    ]
    assert summaries(by_day[date(2026, 12, 2)])[0] == "Early release from school"  # all-day first


def test_monday_week_matches_fixture_week():
    week = week_at(starts_on="monday")
    assert week.start == date(2026, 11, 30)
    assert sum(len(d.items) for d in week.days) == 21  # 19 events; the 3-day trip adds 2 more rows


def test_multi_day_event_shows_on_each_day():
    week = week_at(starts_on="monday")
    trip_days = [d.date for d in week.days if any("school trip" in i.summary for i in d.items)]
    assert trip_days == [date(2026, 12, 4), date(2026, 12, 5), date(2026, 12, 6)]


def test_week_uses_short_times(client, frozen_now):
    html = client.get("/week").content.decode()
    assert '<span class="week-time">7:00 PM</span>' in html  # board call, not the full range
    assert "7:00 PM – 8:00 PM" not in html


def test_colors_and_owners():
    week = week_at(starts_on="monday")
    monday = week.days[0]
    dentist = next(i for i in monday.items if i.summary == "Dentist")
    assert (dentist.who, dentist.color) == ("Tempe", "#DB2777")
    review = next(i for i in monday.items if i.summary == "Architecture review")
    assert (review.who, review.color) == ("Scott", "#2563EB")


def test_today_and_past_flags():
    week = week_at()
    flags = {d.date: (d.is_today, d.is_past) for d in week.days}
    assert flags[date(2026, 12, 2)] == (True, False)
    assert flags[date(2026, 12, 1)] == (False, True)
    assert flags[date(2026, 12, 3)] == (False, False)
    wednesday = next(d for d in week.days if d.is_today)
    assert [i.is_past for i in wednesday.items if not i.all_day] == [True, True, False]


def test_other_weeks_follow_the_offset():
    later = week_at(offset=1)
    assert later.start == date(2026, 12, 6)
    assert not any(d.is_today for d in later.days)


def test_offline_ha_keeps_seven_empty_days():
    moment = FROZEN_NOW
    week = build_week(MockHomeAssistant(offline=True), moment)
    assert week.error and len(week.days) == 7
    assert all(d.items == () for d in week.days)


# --- Views ---------------------------------------------------------------------


def test_week_page(client, frozen_now):
    html = client.get("/week").content.decode()
    assert "This week" in html and "Nov 29 – Dec 5" in html
    assert html.count('<section class="week-day') == 7
    assert "is-today" in html
    assert "Camp Quest board call" in html
    assert 'hx-get="/kiosk/week?w=-1"' in html and 'hx-get="/kiosk/week?w=1"' in html
    assert 'href="/"' in html


def test_week_partial_navigation(client, frozen_now):
    html = client.get("/kiosk/week?w=1").content.decode()
    assert "<html" not in html
    assert "Next week" in html and "Dec 6 – 12" in html
    assert 'hx-get="/kiosk/week?w=0"' in html  # "This week" button
    assert 'hx-get="/kiosk/week?w=2"' in html


def test_bad_offset_falls_back(client, frozen_now):
    assert "This week" in client.get("/kiosk/week?w=abc").content.decode()


def test_family_view_links_to_week(client, frozen_now):
    assert 'href="/week"' in client.get("/").content.decode()


def test_busy_day_overflow(client, frozen_now, monkeypatch):
    from datetime import timedelta

    from hub.integrations.homeassistant import CalendarEvent

    class Busy(MockHomeAssistant):
        def get_events(self, calendar_ids, start, end):
            base = datetime(2026, 12, 2, 7, 0, tzinfo=NY)
            return [
                CalendarEvent(
                    "calendar.family",
                    f"Thing {n}",
                    base + timedelta(hours=n),
                    base + timedelta(hours=n, minutes=30),
                    False,
                )
                for n in range(10)
            ]

    monkeypatch.setattr(homeassistant, "_mock_singleton", Busy())
    html = client.get("/week").content.decode()
    assert "Thing 6" in html and "Thing 7" not in html
    assert "+ 3 more" in html


def test_week_needs_enrolled_screen(client, frozen_now, settings):
    settings.KIOSK_REQUIRE_DEVICE = True
    assert client.get("/week").status_code == 403
    assert client.get("/kiosk/week").status_code == 403


def test_week_start_setting(client, frozen_now, settings):
    settings.KIOSK_WEEK_STARTS_ON = "monday"
    assert "Nov 30 – Dec 6" in client.get("/week").content.decode()
