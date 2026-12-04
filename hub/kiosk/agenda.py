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


def build_today_agenda(adapter: HomeAssistantAdapter, now_local: datetime) -> Agenda:
    """Merge today's events from every calendar, all-day first, then by start time."""
    day = now_local.date()
    tz = now_local.tzinfo
    day_start = datetime.combine(day, time.min, tzinfo=tz)
    day_end = day_start + timedelta(days=1)

    try:
        calendars = adapter.list_calendars()
        events = adapter.get_events([c.entity_id for c in calendars], day_start, day_end)
    except HomeAssistantError as exc:
        log.warning("Agenda unavailable: %s", exc)
        return Agenda(day=day, items=(), error="Calendar is offline. Showing nothing for now.")

    names = {c.entity_id: c.name for c in calendars}
    directory = person_directory()
    rows = []
    for event in events:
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
    return Agenda(day=day, items=tuple(item for _, item in rows))
