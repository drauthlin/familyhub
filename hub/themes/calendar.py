"""Which season or holiday a date falls in (M16). Pure functions, no database."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from hub.themes.registry import THEMES


def easter(year: int) -> date:
    """Western Easter Sunday (the anonymous Gregorian algorithm)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    ell = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * ell) // 451
    month = (h + ell - 7 * m + 114) // 31
    day = (h + ell - 7 * m + 114) % 31 + 1
    return date(year, month, day)


def thanksgiving(year: int) -> date:
    """The fourth Thursday of November (US)."""
    first = date(year, 11, 1)
    first_thursday = 1 + (3 - first.weekday()) % 7
    return date(year, 11, first_thursday + 21)


def season_for(day: date) -> str:
    """Meteorological seasons: the slug of a season theme."""
    if day.month in (12, 1, 2):
        return "winter"
    if day.month in (3, 4, 5):
        return "spring"
    if day.month in (6, 7, 8):
        return "summer"
    return "autumn"


def span_label(start: date, end: date, *, with_years: bool = False) -> str:
    """ "Jul 14–20", "Dec 28–Jan 3" or, for one day, "Aug 24".

    With `with_years` (a one-time event), a span that crosses a year end names both years:
    "Jan 5, 2026–Jan 3, 2027". Yearly events and holiday windows leave it off.
    """

    def part(d: date, year: bool = False) -> str:
        return f"{d:%b} {d.day}, {d.year}" if year else f"{d:%b} {d.day}"

    if start == end:
        return part(start)
    if (start.year, start.month) == (end.year, end.month):
        return f"{part(start)}–{end.day}"
    crosses = with_years and start.year != end.year
    return f"{part(start, crosses)}–{part(end, crosses)}"


@dataclass(frozen=True)
class Window:
    slug: str
    name: str
    start: date
    end: date

    @property
    def label(self) -> str:
        return f"{self.name} ({span_label(self.start, self.end)})"


def _window(slug: str, start: date, end: date) -> Window:
    return Window(slug, THEMES[slug].name, start, end)


def holiday_windows(year: int) -> list[Window]:
    """This year's windows, in precedence order (earlier wins an overlap).

    The New Year window runs from Dec 31 of the year before into Jan 2 of `year`.
    """
    easter_day = easter(year)
    thanks = thanksgiving(year)
    return [
        _window("new_year", date(year - 1, 12, 31), date(year, 1, 2)),
        _window("valentines", date(year, 2, 7), date(year, 2, 14)),
        _window("st_patricks", date(year, 3, 10), date(year, 3, 17)),
        _window("easter", easter_day - timedelta(days=6), easter_day),
        _window("fourth_of_july", date(year, 6, 30), date(year, 7, 5)),
        _window("halloween", date(year, 10, 25), date(year, 10, 31)),
        _window("thanksgiving", thanks - timedelta(days=4), thanks + timedelta(days=1)),
        _window("christmas", date(year, 12, 18), date(year, 12, 26)),
    ]


def holiday_for(day: date) -> Window | None:
    # Next year's list matters only for Dec 31, which opens next year's New Year window.
    for year in (day.year, day.year + 1):
        for window in holiday_windows(year):
            if window.start <= day <= window.end:
                return window
    return None


def _is_leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def anniversary(year: int, month: int, day: int) -> date:
    """That month and day in `year`. Feb 29 falls on Feb 28 in a non-leap year."""
    if month == 2 and day == 29 and not _is_leap(year):
        return date(year, 2, 28)
    return date(year, month, day)


def has_birthday(day: date, birthday: date) -> bool:
    """Is `day` the person's birthday? Only the month and day of `birthday` matter."""
    return anniversary(day.year, birthday.month, birthday.day) == day


def event_occurrence(day: date, start: date, end: date, repeats: bool) -> tuple[date, date] | None:
    """The occurrence of an event that contains `day`, as (first day, last day), or None.

    A one-time event matches its exact dates. A yearly event matches the same month and day
    window in every year from the one it started in; the window keeps its length, so a
    Dec 28 to Jan 3 event runs over the year end, and one that starts on Feb 29 starts on
    Feb 28 in a non-leap year.
    """
    if not repeats:
        return (start, end) if start <= day <= end else None
    length = end - start
    for year in (day.year - 1, day.year):  # the window may have started last year
        if year < start.year:
            continue
        first = anniversary(year, start.month, start.day)
        last = first + length
        if first <= day <= last:
            return first, last
    return None
