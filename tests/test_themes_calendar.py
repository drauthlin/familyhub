"""Season and holiday date rules (M16)."""

from datetime import date

import pytest

from hub.themes import calendar as cal
from hub.themes.registry import THEMES


@pytest.mark.parametrize(
    ("year", "expected"),
    [
        (2008, date(2008, 3, 23)),
        (2024, date(2024, 3, 31)),
        (2025, date(2025, 4, 20)),
        (2026, date(2026, 4, 5)),
        (2027, date(2027, 3, 28)),
        (2038, date(2038, 4, 25)),
    ],
)
def test_easter(year, expected):
    assert cal.easter(year) == expected


@pytest.mark.parametrize(
    ("year", "expected"),
    [
        (2024, date(2024, 11, 28)),
        (2025, date(2025, 11, 27)),
        (2026, date(2026, 11, 26)),
        (2027, date(2027, 11, 25)),
    ],
)
def test_thanksgiving(year, expected):
    assert cal.thanksgiving(year) == expected


@pytest.mark.parametrize(
    ("day", "season"),
    [
        (date(2026, 11, 30), "autumn"),
        (date(2026, 12, 1), "winter"),
        (date(2027, 2, 28), "winter"),
        (date(2028, 2, 29), "winter"),
        (date(2027, 3, 1), "spring"),
        (date(2027, 5, 31), "spring"),
        (date(2027, 6, 1), "summer"),
        (date(2027, 8, 31), "summer"),
        (date(2027, 9, 1), "autumn"),
    ],
)
def test_season_for(day, season):
    assert cal.season_for(day) == season


@pytest.mark.parametrize(
    ("day", "slug"),
    [
        (date(2026, 10, 24), None),
        (date(2026, 10, 25), "halloween"),
        (date(2026, 10, 31), "halloween"),
        (date(2026, 11, 1), None),
        (date(2026, 11, 21), None),
        (date(2026, 11, 22), "thanksgiving"),  # Sunday before Thursday Nov 26
        (date(2026, 11, 27), "thanksgiving"),  # the Friday after
        (date(2026, 11, 28), None),
        (date(2026, 12, 17), None),
        (date(2026, 12, 18), "christmas"),
        (date(2026, 12, 26), "christmas"),
        (date(2026, 12, 27), None),
        (date(2026, 12, 30), None),
        (date(2026, 12, 31), "new_year"),
        (date(2027, 1, 1), "new_year"),
        (date(2027, 1, 2), "new_year"),
        (date(2027, 1, 3), None),
        (date(2027, 2, 6), None),
        (date(2027, 2, 7), "valentines"),
        (date(2027, 2, 14), "valentines"),
        (date(2027, 2, 15), None),
        (date(2027, 3, 9), None),
        (date(2027, 3, 10), "st_patricks"),
        (date(2027, 3, 17), "st_patricks"),
        (date(2026, 3, 29), None),  # Easter 2026 is Apr 5; its week starts Mar 30
        (date(2026, 3, 30), "easter"),
        (date(2026, 4, 5), "easter"),
        (date(2026, 4, 6), None),
        (date(2027, 6, 29), None),
        (date(2027, 6, 30), "fourth_of_july"),
        (date(2027, 7, 5), "fourth_of_july"),
        (date(2027, 7, 6), None),
    ],
)
def test_holiday_windows(day, slug):
    window = cal.holiday_for(day)
    assert (window.slug if window else None) == slug


def test_overlap_goes_to_the_earlier_holiday():
    # Easter 2008 is Mar 23, so its week (Mar 17-23) overlaps St. Patrick's Day (Mar 10-17).
    assert cal.holiday_for(date(2008, 3, 17)).slug == "st_patricks"
    assert cal.holiday_for(date(2008, 3, 18)).slug == "easter"


def test_label_reads_well():
    window = cal.holiday_for(date(2026, 10, 28))
    assert window.label == "Halloween (Oct 25–31)"


def test_every_window_is_a_real_holiday_theme():
    for window in cal.holiday_windows(2026):
        assert THEMES[window.slug].kind == "holiday"
        assert window.name == THEMES[window.slug].name
    for slug in ("winter", "spring", "summer", "autumn"):
        assert THEMES[slug].kind == "season"


def test_a_one_time_span_across_a_year_end_names_both_years():
    label = cal.span_label(date(2026, 1, 5), date(2027, 1, 3), with_years=True)
    assert label == "Jan 5, 2026–Jan 3, 2027"


def test_years_are_left_out_unless_the_span_crosses_a_year_end():
    assert cal.span_label(date(2026, 7, 14), date(2026, 7, 20), with_years=True) == "Jul 14–20"
    label = cal.span_label(date(2026, 3, 20), date(2026, 5, 2), with_years=True)
    assert label == "Mar 20–May 2"
    assert cal.span_label(date(2026, 8, 24), date(2026, 8, 24), with_years=True) == "Aug 24"
    # yearly events and holiday windows keep the short label
    assert cal.span_label(date(2026, 12, 28), date(2027, 1, 3)) == "Dec 28–Jan 3"
