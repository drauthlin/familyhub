"""Mock Home Assistant adapter backed by JSON fixtures.

Calendar fixtures store events as a weekday offset (0 = Monday) plus a local
time. The pattern repeats every week, so any week the app asks for is
populated, and tests get deterministic data by freezing the clock.

Do not import this module outside hub.integrations: use get_adapter().
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable, Sequence
from datetime import date, datetime, time, timedelta
from functools import cache
from pathlib import Path
from zoneinfo import ZoneInfo

from django.conf import settings

from hub.core import clock
from hub.integrations.homeassistant import (
    AdapterHealth,
    CalendarEvent,
    CalendarInfo,
    HomeAssistantError,
    NewEvent,
    TodoItem,
    TodoStatus,
    WeatherNow,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@cache
def load_fixture(name: str) -> dict:
    with (FIXTURES_DIR / name).open(encoding="utf-8") as fh:
        return json.load(fh)


def _parse_hhmm(value: str) -> time:
    hour, minute = value.split(":")
    return time(int(hour), int(minute))


def _overlaps(event: CalendarEvent, start: datetime, end: datetime, tz: ZoneInfo) -> bool:
    if event.all_day:
        ev_start = datetime.combine(event.start, time.min, tzinfo=tz)
        ev_end = datetime.combine(event.end, time.min, tzinfo=tz)
    else:
        ev_start, ev_end = event.start, event.end
    return ev_start < end and ev_end > start


class MockHomeAssistant:
    """In-memory HA stand-in. Writes are kept in memory for the process lifetime."""

    def __init__(
        self,
        now: Callable[[], datetime] | None = None,
        offline: bool = False,
    ) -> None:
        self._now = now or clock.now
        self.offline = offline
        self.created_events: list[tuple[str, NewEvent]] = []
        self.service_calls: list[tuple[str, str, dict]] = []
        self._todos: dict[str, list[TodoItem]] = {
            list_id: [
                TodoItem(
                    uid=item["uid"],
                    summary=item["summary"],
                    status=item["status"],
                    description=item.get("description", ""),
                )
                for item in items
            ]
            for list_id, items in load_fixture("todo.json")["lists"].items()
        }

    # --- helpers ---------------------------------------------------------
    @property
    def _tz(self) -> ZoneInfo:
        return ZoneInfo(settings.TIME_ZONE)

    def _check_online(self) -> None:
        if self.offline:
            raise HomeAssistantError("Home Assistant (mock) is offline")

    def _week_monday(self) -> date:
        today = self._now().astimezone(self._tz).date()
        return today - timedelta(days=today.weekday())

    def _fixture_events(self, monday: date | None = None) -> list[CalendarEvent]:
        """Fixture events for the week starting `monday` (default: this week)."""
        monday = monday or self._week_monday()
        tz = self._tz
        events: list[CalendarEvent] = []
        for cal in load_fixture("calendars.json")["calendars"]:
            for idx, raw in enumerate(cal["events"]):
                day = monday + timedelta(days=raw["day"])
                uid = f"mock-{cal['entity_id']}-{monday.isoformat()}-{idx}"
                if raw.get("all_day"):
                    events.append(
                        CalendarEvent(
                            calendar_id=cal["entity_id"],
                            summary=raw["summary"],
                            start=day,
                            end=day + timedelta(days=raw.get("days", 1)),
                            all_day=True,
                            uid=uid,
                            location=raw.get("location", ""),
                        )
                    )
                else:
                    events.append(
                        CalendarEvent(
                            calendar_id=cal["entity_id"],
                            summary=raw["summary"],
                            start=datetime.combine(day, _parse_hhmm(raw["start"]), tzinfo=tz),
                            end=datetime.combine(day, _parse_hhmm(raw["end"]), tzinfo=tz),
                            all_day=False,
                            uid=uid,
                            location=raw.get("location", ""),
                        )
                    )
        return events

    # --- HomeAssistantAdapter --------------------------------------------
    def health(self) -> AdapterHealth:
        if self.offline:
            return AdapterHealth(ok=False, mode="mock", detail="mock set offline")
        return AdapterHealth(ok=True, mode="mock", detail="fixture data")

    def list_calendars(self) -> list[CalendarInfo]:
        self._check_online()
        return [
            CalendarInfo(entity_id=c["entity_id"], name=c["name"])
            for c in load_fixture("calendars.json")["calendars"]
        ]

    def get_events(
        self, calendar_ids: Sequence[str], start: datetime, end: datetime
    ) -> list[CalendarEvent]:
        self._check_online()
        wanted = set(calendar_ids)
        tz = self._tz
        created = [
            CalendarEvent(
                calendar_id=cal_id,
                summary=ev.summary,
                start=ev.start,
                end=ev.end,
                all_day=not isinstance(ev.start, datetime),
                uid=f"mock-created-{i}",
                location=ev.location,
                description=ev.description,
            )
            for i, (cal_id, ev) in enumerate(self.created_events)
        ]
        # Repeat the weekly pattern over every week the window touches (one extra
        # week back so multi-day events that started earlier still show).
        first_monday = start.astimezone(tz).date()
        first_monday -= timedelta(days=first_monday.weekday() + 7)
        last_day = end.astimezone(tz).date()
        fixture: list[CalendarEvent] = []
        monday = first_monday
        while monday <= last_day:
            fixture.extend(self._fixture_events(monday))
            monday += timedelta(days=7)
        return [
            ev
            for ev in fixture + created
            if ev.calendar_id in wanted and _overlaps(ev, start, end, tz)
        ]

    def create_event(self, calendar_id: str, event: NewEvent) -> None:
        self._check_online()
        known = {c.entity_id for c in self.list_calendars()}
        if calendar_id not in known:
            raise HomeAssistantError(f"Unknown calendar {calendar_id}")
        self.created_events.append((calendar_id, event))

    def get_weather(self, entity_id: str) -> WeatherNow | None:
        self._check_online()
        raw = load_fixture("weather.json")["entities"].get(entity_id)
        return WeatherNow(**raw) if raw else None

    def get_todo_items(self, list_id: str) -> list[TodoItem]:
        self._check_online()
        if list_id not in self._todos:
            raise HomeAssistantError(f"Unknown to-do list {list_id}")
        return list(self._todos[list_id])

    def add_todo_item(self, list_id: str, summary: str, description: str = "") -> None:
        self._check_online()
        self._todos.setdefault(list_id, []).append(
            TodoItem(
                uid=uuid.uuid4().hex,
                summary=summary,
                status="needs_action",
                description=description,
            )
        )

    def set_todo_status(self, list_id: str, uid: str, status: TodoStatus) -> None:
        self._check_online()
        items = self._todos.get(list_id, [])
        for i, item in enumerate(items):
            if item.uid == uid:
                items[i] = TodoItem(item.uid, item.summary, status, item.description, item.due)
                return
        raise HomeAssistantError(f"Unknown to-do item {uid}")

    def remove_todo_item(self, list_id: str, uid: str) -> None:
        self._check_online()
        self._todos[list_id] = [i for i in self._todos.get(list_id, []) if i.uid != uid]

    def remove_completed_todo_items(self, list_id: str) -> None:
        self._check_online()
        self._todos[list_id] = [i for i in self._todos.get(list_id, []) if i.status != "completed"]

    def call_service(self, domain: str, service: str, data: dict) -> dict | None:
        self._check_online()
        self.service_calls.append((domain, service, dict(data)))
        return None
