"""Build today's agenda for the kiosk from all HA calendars."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from hub.integrations.homeassistant import (
    CalendarEvent,
    HomeAssistantAdapter,
    HomeAssistantError,
)
from hub.kiosk.people import Directory, person_directory

log = logging.getLogger(__name__)

# A trailing "[Name]" tag links a shared-calendar event to a person.
TAG_RE = re.compile(r"\s*\[([^\[\]]+)\]\s*$")


@dataclass(frozen=True)
class AgendaItem:
    summary: str
    time_label: str
    who: str
    owner_slug: str | None  # None for shared/family events
    color: str
    location: str
    all_day: bool
    is_past: bool
    is_now: bool

    @property
    def short_time(self) -> str:
        """Compact label for narrow columns: '4:00 PM', 'Until 8:00 AM', 'All day'."""
        if self.time_label.startswith(("From ", "Until ", "All day")):
            return self.time_label.removeprefix("From ")
        return self.time_label.split(" – ")[0]


@dataclass(frozen=True)
class Agenda:
    day: date
    items: tuple[AgendaItem, ...]
    error: str | None = None


def format_time(value: datetime) -> str:
    """'4:00 PM' style, without platform-specific strftime flags."""
    hour = value.hour % 12 or 12
    suffix = "AM" if value.hour < 12 else "PM"
    return f"{hour}:{value.minute:02d} {suffix}"


def _split_tag(summary: str, directory: Directory):
    match = TAG_RE.search(summary)
    if match:
        person = directory.by_name(match.group(1))
        if person:
            return summary[: match.start()].strip(), person
    return summary, None


def _time_label(event: CalendarEvent, day: date, day_start: datetime, day_end: datetime) -> str:
    if event.all_day:
        total = (event.end - event.start).days
        if total > 1:
            return f"All day · day {(day - event.start).days + 1} of {total}"
        return "All day"
    starts_today = event.start >= day_start
    ends_today = event.end <= day_end
    if starts_today and ends_today:
        return f"{format_time(event.start)} – {format_time(event.end)}"
    if ends_today:
        return f"Until {format_time(event.end)}"
    if starts_today:
        return f"From {format_time(event.start)}"
    return "All day"


def build_day_items(
    events: list[CalendarEvent],
    day: date,
    now_local: datetime,
    names: dict[str, str],
    directory: Directory,
) -> tuple[AgendaItem, ...]:
    """Agenda rows for one day from already-fetched events: all-day first, then by time."""
    tz = now_local.tzinfo
    day_start = datetime.combine(day, time.min, tzinfo=tz)
    day_end = day_start + timedelta(days=1)
    rows = []
    for event in events:
        if not _overlaps_day(event, day, day_start, day_end):
            continue
        summary, tagged = _split_tag(event.summary, directory)
        owner = tagged or directory.by_calendar(event.calendar_id)
        who = owner.name if owner else names.get(event.calendar_id, "Family")
        color = owner.color if owner else directory.family_color

        if event.all_day:
            is_past = is_now = False
            sort_start = day_start
        else:
            is_past = event.end <= now_local
            is_now = event.start <= now_local < event.end
            sort_start = max(event.start, day_start)

        item = AgendaItem(
            summary=summary,
            time_label=_time_label(event, day, day_start, day_end),
            who=who,
            owner_slug=owner.slug if owner else None,
            color=color,
            location=event.location,
            all_day=event.all_day,
            is_past=is_past,
            is_now=is_now,
        )
        rows.append(((not event.all_day, sort_start, summary.casefold()), item))

    rows.sort(key=lambda row: row[0])
    return tuple(item for _, item in rows)


def _overlaps_day(event: CalendarEvent, day: date, day_start: datetime, day_end: datetime) -> bool:
    if event.all_day:
        return event.start <= day < event.end
    return event.start < day_end and event.end > day_start


def fetch_events(adapter: HomeAssistantAdapter, start: datetime, end: datetime):
    """All events from every calendar in [start, end), plus calendar display names."""
    calendars = adapter.list_calendars()
    events = adapter.get_events([c.entity_id for c in calendars], start, end)
    return events, {c.entity_id: c.name for c in calendars}


def build_today_agenda(adapter: HomeAssistantAdapter, now_local: datetime) -> Agenda:
    """Merge today's events from every calendar, all-day first, then by start time."""
    day = now_local.date()
    day_start = datetime.combine(day, time.min, tzinfo=now_local.tzinfo)
    try:
        events, names = fetch_events(adapter, day_start, day_start + timedelta(days=1))
    except HomeAssistantError as exc:
        log.warning("Agenda unavailable: %s", exc)
        return Agenda(day=day, items=(), error="Calendar is offline. Showing nothing for now.")
    return Agenda(day=day, items=build_day_items(events, day, now_local, names, person_directory()))
