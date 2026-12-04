"""Seven-day view of every family calendar."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from hub.integrations.homeassistant import HomeAssistantAdapter, HomeAssistantError
from hub.kiosk.agenda import AgendaItem, build_day_items, fetch_events
from hub.kiosk.people import person_directory

log = logging.getLogger(__name__)

MAX_WEEK_OFFSET = 52  # how far back/forward the arrows go
WEEKDAY_NUMBERS = {"monday": 0, "sunday": 6}


@dataclass(frozen=True)
class WeekDay:
    date: date
    is_today: bool
    is_past: bool
    items: tuple[AgendaItem, ...]


@dataclass(frozen=True)
class Week:
    start: date
    offset: int
    today: date
    days: tuple[WeekDay, ...]
    error: str | None = None

    @property
    def end(self) -> date:
        return self.start + timedelta(days=6)

    @property
    def label(self) -> str:
        """'Nov 29 – Dec 5' or 'Dec 6 – 12', with the year when it isn't this year's."""
        start, end = self.start, self.end
        left = f"{start:%b} {start.day}"
        right = f"{end.day}" if start.month == end.month else f"{end:%b} {end.day}"
        label = f"{left} – {right}"
        if end.year != self.today.year or start.year != end.year:
            label += f", {end.year}"
        return label


def week_start_for(day: date, starts_on: str) -> date:
    first = WEEKDAY_NUMBERS[starts_on]
    return day - timedelta(days=(day.weekday() - first) % 7)


def clamp_offset(raw) -> int:
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return 0
    return max(-MAX_WEEK_OFFSET, min(MAX_WEEK_OFFSET, value))


def build_week(
    adapter: HomeAssistantAdapter, now_local: datetime, offset: int = 0, starts_on: str = "sunday"
) -> Week:
    today = now_local.date()
    start = week_start_for(today, starts_on) + timedelta(weeks=offset)
    range_start = datetime.combine(start, time.min, tzinfo=now_local.tzinfo)
    range_end = range_start + timedelta(days=7)
    dates = [start + timedelta(days=i) for i in range(7)]

    try:
        events, names = fetch_events(adapter, range_start, range_end)
    except HomeAssistantError as exc:
        log.warning("Week view unavailable: %s", exc)
        empty = tuple(WeekDay(d, d == today, d < today, ()) for d in dates)
        return Week(
            start, offset, today, empty, error="Calendar is offline. Showing nothing for now."
        )

    directory = person_directory()
    days = tuple(
        WeekDay(
            date=d,
            is_today=d == today,
            is_past=d < today,
            items=build_day_items(events, d, now_local, names, directory),
        )
        for d in dates
    )
    return Week(start, offset, today, days)
