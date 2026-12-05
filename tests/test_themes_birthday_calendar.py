"""Birthday and event date rules (M16 stage C). Pure functions, no database."""

from datetime import date

import pytest

from hub.themes import calendar as cal

CAMP = (date(2026, 7, 14), date(2026, 7, 20))
BREAK = (date(2026, 12, 28), date(2027, 1, 3))  # spans a year end
LEAP_DAY = (date(2028, 2, 29), date(2028, 2, 29))


@pytest.mark.parametrize(
    ("year", "expected"),
    [
        (2027, date(2027, 2, 28)),
        (2028, date(2028, 2, 29)),
        (2000, date(2000, 2, 29)),
        (2100, date(2100, 2, 28)),
    ],
)
def test_feb_29_falls_on_feb_28_in_non_leap_years(year, expected):
    assert cal.anniversary(year, 2, 29) == expected


def test_other_days_are_unchanged():
    assert cal.anniversary(2027, 12, 2) == date(2027, 12, 2)
    assert cal.anniversary(2027, 2, 28) == date(2027, 2, 28)


def test_a_birthday_falls_on_its_month_and_day():
    born = date(2014, 12, 2)
    assert cal.has_birthday(date(2026, 12, 2), born)
    assert cal.has_birthday(date(2014, 12, 2), born)
    assert not cal.has_birthday(date(2026, 12, 3), born)
    assert not cal.has_birthday(date(2026, 11, 2), born)


def test_a_leap_day_birthday_is_kept_on_feb_28_in_other_years():
    born = date(2016, 2, 29)
    assert cal.has_birthday(date(2027, 2, 28), born)
    assert not cal.has_birthday(date(2027, 3, 1), born)
    assert cal.has_birthday(date(2028, 2, 29), born)
    assert not cal.has_birthday(date(2028, 2, 28), born)


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2026, 7, 14), CAMP),
        (date(2026, 7, 20), CAMP),
        (date(2026, 7, 13), None),
        (date(2026, 7, 21), None),
        (date(2027, 7, 15), None),  # does not repeat
    ],
)
def test_a_one_time_event_matches_its_exact_dates(day, expected):
    assert cal.event_occurrence(day, *CAMP, repeats=False) == expected


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2026, 7, 14), CAMP),
        (date(2027, 7, 15), (date(2027, 7, 14), date(2027, 7, 20))),
        (date(2031, 7, 20), (date(2031, 7, 14), date(2031, 7, 20))),
        (date(2027, 7, 21), None),
        (date(2027, 7, 13), None),
        (date(2025, 7, 15), None),  # before the event first happened
    ],
)
def test_a_yearly_event_matches_month_and_day_windows(day, expected):
    assert cal.event_occurrence(day, *CAMP, repeats=True) == expected


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2026, 12, 28), BREAK),
        (date(2027, 1, 2), BREAK),
        (date(2027, 1, 3), BREAK),
        (date(2027, 1, 4), None),
        (date(2026, 12, 27), None),
        (date(2027, 12, 31), (date(2027, 12, 28), date(2028, 1, 3))),
        (date(2028, 1, 3), (date(2027, 12, 28), date(2028, 1, 3))),
        (date(2028, 1, 4), None),
    ],
)
def test_a_yearly_event_can_span_the_new_year(day, expected):
    assert cal.event_occurrence(day, *BREAK, repeats=True) == expected


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2028, 2, 29), LEAP_DAY),
        (date(2029, 2, 28), (date(2029, 2, 28), date(2029, 2, 28))),
        (date(2032, 2, 29), (date(2032, 2, 29), date(2032, 2, 29))),
        (date(2029, 3, 1), None),
        (date(2028, 2, 28), None),
    ],
)
def test_a_yearly_event_on_feb_29_moves_to_feb_28(day, expected):
    assert cal.event_occurrence(day, *LEAP_DAY, repeats=True) == expected


@pytest.mark.parametrize(
    ("start", "end", "label"),
    [
        (date(2026, 7, 14), date(2026, 7, 20), "Jul 14–20"),
        (date(2026, 12, 28), date(2027, 1, 3), "Dec 28–Jan 3"),
        (date(2026, 8, 24), date(2026, 8, 24), "Aug 24"),
        (date(2026, 6, 29), date(2026, 7, 2), "Jun 29–Jul 2"),
    ],
)
def test_span_label(start, end, label):
    assert cal.span_label(start, end) == label


def test_holiday_windows_still_label_the_same_way():
    window = cal.holiday_for(date(2026, 10, 28))
    assert window.label == "Halloween (Oct 25–31)"
    assert cal.holiday_for(date(2027, 1, 1)).label == "New Year (Dec 31–Jan 2)"
