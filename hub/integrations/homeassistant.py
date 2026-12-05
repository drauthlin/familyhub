"""The ONE Home Assistant adapter module.

Every Home Assistant interaction in Family Hub goes through the interface defined
here. Views and services call `get_adapter()` and never import an implementation
module (`ha_mock`, `ha_live`) directly.

`HA_MODE=mock` (the default) serves fixture data so the whole app runs without
Home Assistant. `HA_MODE=live` uses the REST API at HA_URL with HA_TOKEN.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal, Protocol, runtime_checkable

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

TodoStatus = Literal["needs_action", "completed"]


@dataclass(frozen=True)
class CalendarInfo:
    entity_id: str  # e.g. "calendar.family"
    name: str


@dataclass(frozen=True)
class CalendarEvent:
    """One calendar event.

    Timed events use aware datetimes. All-day events use dates, with `end`
    exclusive (as HA and iCalendar do): a one-day event on Mon has end = Tue.
    """

    calendar_id: str
    summary: str
    start: datetime | date
    end: datetime | date
    all_day: bool
    uid: str | None = None
    location: str = ""
    description: str = ""


@dataclass(frozen=True)
class NewEvent:
    summary: str
    start: datetime | date
    end: datetime | date
    description: str = ""
    location: str = ""


@dataclass(frozen=True)
class WeatherNow:
    condition: str
    temperature: float
    unit: str
    high: float | None = None
    low: float | None = None
    precip_chance: int | None = None


@dataclass(frozen=True)
class TodoItem:
    uid: str
    summary: str
    status: TodoStatus
    description: str = ""
    due: date | None = None


@dataclass(frozen=True)
class StateChange:
    """One `state_changed` event from HA's event stream (entity id and new state)."""

    entity_id: str
    state: str | None = None


# First item of every watch_state_changes() stream, once HA has accepted the
# subscription, so callers can tell "connected, quiet" from "still connecting".
STREAM_CONNECTED = StateChange(entity_id="", state="connected")


@dataclass(frozen=True)
class AdapterHealth:
    ok: bool
    mode: Literal["mock", "live"]
    detail: str = ""


class HomeAssistantError(Exception):
    """HA is unreachable or returned an error. Messages must never contain the token."""


@runtime_checkable
class HomeAssistantAdapter(Protocol):
    def health(self) -> AdapterHealth: ...

    # Calendar
    def list_calendars(self) -> list[CalendarInfo]: ...

    def get_events(
        self, calendar_ids: Sequence[str], start: datetime, end: datetime
    ) -> list[CalendarEvent]: ...

    def create_event(self, calendar_id: str, event: NewEvent) -> None: ...

    # Weather
    def get_weather(self, entity_id: str) -> WeatherNow | None: ...

    # To-do lists (used if ADR 0003 picks HA to-do entities for lists)
    def get_todo_items(self, list_id: str) -> list[TodoItem]: ...

    def add_todo_item(self, list_id: str, summary: str, description: str = "") -> None: ...

    def set_todo_status(self, list_id: str, uid: str, status: TodoStatus) -> None: ...

    def remove_todo_item(self, list_id: str, uid: str) -> None: ...

    def remove_completed_todo_items(self, list_id: str) -> None: ...

    # Live updates: yields STREAM_CONNECTED, then state changes until the stream drops, then raises
    # HomeAssistantError. The caller (hub.live.ha_stream) reconnects with backoff.
    def watch_state_changes(self) -> AsyncIterator[StateChange]: ...

    # Phase 3 hook (screen time goes ONLY through HA services). Unused in Phase 2.
    def call_service(self, domain: str, service: str, data: dict) -> dict | None: ...


_mock_singleton: HomeAssistantAdapter | None = None
_live_singleton: HomeAssistantAdapter | None = None


def get_adapter() -> HomeAssistantAdapter:
    """Return the adapter for settings.HA_MODE."""
    global _mock_singleton, _live_singleton
    mode = settings.HA_MODE
    if mode == "mock":
        if _mock_singleton is None:
            from hub.integrations.ha_mock import MockHomeAssistant

            _mock_singleton = MockHomeAssistant()
        return _mock_singleton
    if mode == "live":
        if _live_singleton is None:
            if not settings.HA_TOKEN:
                raise ImproperlyConfigured("HA_MODE=live needs HA_TOKEN (see docs/ha-setup.md).")
            from hub.integrations.ha_live import LiveHomeAssistant

            _live_singleton = LiveHomeAssistant(
                settings.HA_URL, settings.HA_TOKEN, timeout=settings.HA_TIMEOUT_SECONDS
            )
        return _live_singleton
    raise ImproperlyConfigured(f"Unknown HA_MODE {mode!r}; expected 'mock' or 'live'.")


def reset_adapter() -> None:
    """Drop the cached adapter (tests, settings changes)."""
    global _mock_singleton, _live_singleton
    if _live_singleton is not None:
        _live_singleton.close()
    _mock_singleton = None
    _live_singleton = None
