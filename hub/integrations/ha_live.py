"""Live Home Assistant adapter (REST API).

Imported only by hub.integrations.homeassistant.get_adapter(). Talks to exactly
one host: settings.HA_URL. The token is sent only as an Authorization header
and must never appear in logs, exceptions or responses.

Reads: health, calendars, events, weather, to-do items. Writes: calendar
events (calendar.create_event) and to-do items (todo.* services). Other
services (screen time) wait for Phase 3.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Sequence
from datetime import date, datetime
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx
import websockets
from django.conf import settings
from websockets.asyncio.client import connect as ws_connect

from hub.integrations.homeassistant import (
    STREAM_CONNECTED,
    AdapterHealth,
    CalendarEvent,
    CalendarInfo,
    HomeAssistantError,
    NewEvent,
    StateChange,
    TodoItem,
    TodoStatus,
    WeatherNow,
)

log = logging.getLogger(__name__)

# httpx logs request lines at INFO; keep it quiet so URLs and timing stay out of
# kiosk logs. It never logs headers, so the token is not exposed either way.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logging.getLogger("websockets").setLevel(logging.WARNING)

# HA's WebSocket messages can be large (a full state object per event).
WS_MAX_MESSAGE_BYTES = 4 * 1024 * 1024


def websocket_url(base_url: str) -> str:
    """http://host:8123 -> ws://host:8123/api/websocket (https -> wss)."""
    base = base_url.rstrip("/")
    if base.startswith("https://"):
        return "wss://" + base.removeprefix("https://") + "/api/websocket"
    if base.startswith("http://"):
        return "ws://" + base.removeprefix("http://") + "/api/websocket"
    raise HomeAssistantError("HA_URL must start with http:// or https://")


class LiveHomeAssistant:
    def __init__(
        self,
        base_url: str,
        token: str,
        timeout: float = 5.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not token:
            raise HomeAssistantError("HA_TOKEN is not set")
        self._ws_url = websocket_url(base_url)
        self._ws_token = token
        self._ws_timeout = timeout
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            timeout=httpx.Timeout(timeout, connect=min(timeout, 3.0)),
            transport=transport,
            follow_redirects=False,
        )

    def close(self) -> None:
        self._client.close()

    # --- HTTP helpers ----------------------------------------------------
    def _request(self, method: str, path: str, **kwargs) -> object:
        """Send a request and return parsed JSON. Errors never include the token."""
        try:
            response = self._client.request(method, path, **kwargs)
        except httpx.TimeoutException as exc:
            raise HomeAssistantError(f"HA timed out on {method} {path}") from exc
        except httpx.HTTPError as exc:
            raise HomeAssistantError(
                f"HA unreachable on {method} {path} ({type(exc).__name__})"
            ) from exc

        if response.status_code == 401:
            raise HomeAssistantError("HA rejected the token (401)")
        if response.status_code >= 400:
            raise HomeAssistantError(f"HA returned {response.status_code} on {method} {path}")
        try:
            return response.json()
        except ValueError as exc:
            raise HomeAssistantError(f"HA sent invalid JSON on {method} {path}") from exc

    @property
    def _tz(self) -> ZoneInfo:
        return ZoneInfo(settings.TIME_ZONE)

    def _parse_when(self, raw: dict) -> datetime | date:
        if "dateTime" in raw:
            value = datetime.fromisoformat(raw["dateTime"])
            return value if value.tzinfo else value.replace(tzinfo=self._tz)
        if "date" in raw:
            return date.fromisoformat(raw["date"])
        raise HomeAssistantError("HA calendar event has no start/end")

    # --- HomeAssistantAdapter: reads -----------------------------------------
    def health(self) -> AdapterHealth:
        try:
            body = self._request("GET", "/api/")
        except HomeAssistantError as exc:
            return AdapterHealth(ok=False, mode="live", detail=str(exc))
        message = body.get("message", "") if isinstance(body, dict) else ""
        return AdapterHealth(ok=True, mode="live", detail=message or "ok")

    def list_calendars(self) -> list[CalendarInfo]:
        body = self._request("GET", "/api/calendars")
        if not isinstance(body, list):
            raise HomeAssistantError("Unexpected /api/calendars response")
        return [
            CalendarInfo(entity_id=c["entity_id"], name=c.get("name") or c["entity_id"])
            for c in body
        ]

    def get_events(
        self, calendar_ids: Sequence[str], start: datetime, end: datetime
    ) -> list[CalendarEvent]:
        """Fetch events per calendar. One failing calendar is skipped; all failing raises."""
        events: list[CalendarEvent] = []
        failures: list[str] = []
        params = {"start": start.isoformat(), "end": end.isoformat()}
        for cal_id in calendar_ids:
            try:
                body = self._request(
                    "GET", f"/api/calendars/{quote(cal_id, safe='.')}", params=params
                )
                for raw in body:
                    ev_start = self._parse_when(raw["start"])
                    events.append(
                        CalendarEvent(
                            calendar_id=cal_id,
                            summary=raw.get("summary") or "(no title)",
                            start=ev_start,
                            end=self._parse_when(raw["end"]),
                            all_day=not isinstance(ev_start, datetime),
                            uid=raw.get("uid"),
                            location=raw.get("location") or "",
                            description=raw.get("description") or "",
                        )
                    )
            except (HomeAssistantError, KeyError, TypeError, ValueError) as exc:
                log.warning("Skipping calendar %s: %s", cal_id, exc)
                failures.append(cal_id)
        if calendar_ids and len(failures) == len(calendar_ids):
            raise HomeAssistantError("No calendars could be read from HA")
        return events

    def get_weather(self, entity_id: str) -> WeatherNow | None:
        """Current conditions from the entity state; high/low/rain from today's forecast."""
        try:
            state = self._request("GET", f"/api/states/{quote(entity_id, safe='.')}")
        except HomeAssistantError as exc:
            if "404" in str(exc):
                return None
            raise
        attrs = state.get("attributes", {})
        if state.get("state") in (None, "unavailable", "unknown") or "temperature" not in attrs:
            return None

        high = low = precip = None
        try:
            body = self._request(
                "POST",
                "/api/services/weather/get_forecasts?return_response",
                json={"entity_id": entity_id, "type": "daily"},
            )
            forecast = body["service_response"][entity_id]["forecast"]
            if forecast:
                today = forecast[0]
                high = today.get("temperature")
                low = today.get("templow")
                precip = today.get("precipitation_probability")
        except (HomeAssistantError, KeyError, TypeError) as exc:
            log.info("No daily forecast for %s: %s", entity_id, exc)

        return WeatherNow(
            condition=state["state"],
            temperature=float(attrs["temperature"]),
            unit=attrs.get("temperature_unit", ""),
            high=high,
            low=low,
            precip_chance=precip,
        )

    # --- Writes ----------------------------------------------------------------
    def create_event(self, calendar_id: str, event: NewEvent) -> None:
        """calendar.create_event. All-day events use dates with an exclusive end."""
        data: dict = {"entity_id": calendar_id, "summary": event.summary}
        if isinstance(event.start, datetime):
            data["start_date_time"] = event.start.isoformat()
            data["end_date_time"] = event.end.isoformat()
        else:
            data["start_date"] = event.start.isoformat()
            data["end_date"] = event.end.isoformat()
        if event.description:
            data["description"] = event.description
        if event.location:
            data["location"] = event.location
        self._request("POST", "/api/services/calendar/create_event", json=data)

    # --- To-do lists (todo.* services) ---------------------------------------
    def get_todo_items(self, list_id: str) -> list[TodoItem]:
        """todo.get_items for both open and completed items, in HA's order."""
        body = self._request(
            "POST",
            "/api/services/todo/get_items?return_response",
            json={"entity_id": list_id, "status": ["needs_action", "completed"]},
        )
        try:
            raw_items = body["service_response"][list_id]["items"]
        except (KeyError, TypeError) as exc:
            raise HomeAssistantError(f"HA sent no items for {list_id}") from exc
        items = []
        for raw in raw_items:
            due = None
            if raw.get("due"):
                try:
                    due = date.fromisoformat(str(raw["due"])[:10])
                except ValueError:
                    due = None
            items.append(
                TodoItem(
                    uid=str(raw.get("uid", "")),
                    summary=raw.get("summary", ""),
                    status="completed" if raw.get("status") == "completed" else "needs_action",
                    description=raw.get("description") or "",
                    due=due,
                )
            )
        return items

    def _todo_call(self, service: str, data: dict) -> None:
        self._request("POST", f"/api/services/todo/{service}", json=data)

    def add_todo_item(self, list_id: str, summary: str, description: str = "") -> None:
        data = {"entity_id": list_id, "item": summary}
        if description:
            data["description"] = description
        self._todo_call("add_item", data)

    def set_todo_status(self, list_id: str, uid: str, status: TodoStatus) -> None:
        self._todo_call("update_item", {"entity_id": list_id, "item": uid, "status": status})

    def remove_todo_item(self, list_id: str, uid: str) -> None:
        self._todo_call("remove_item", {"entity_id": list_id, "item": uid})

    def remove_completed_todo_items(self, list_id: str) -> None:
        self._todo_call("remove_completed_items", {"entity_id": list_id})

    def call_service(self, domain: str, service: str, data: dict) -> dict | None:
        raise HomeAssistantError("Service calls are not available until Phase 3")

    # --- HomeAssistantAdapter: live updates ------------------------------------
    async def watch_state_changes(self) -> AsyncIterator[StateChange]:
        """Yield `state_changed` events from HA's WebSocket API.

        Protocol: auth_required -> auth -> auth_ok, then subscribe_events. Non-admin
        users may subscribe to `state_changed`. Ends by raising HomeAssistantError
        when the connection drops; error messages never include the token.
        """
        try:
            async with ws_connect(
                self._ws_url,
                open_timeout=self._ws_timeout,
                max_size=WS_MAX_MESSAGE_BYTES,
                proxy=None,  # HA is on the LAN; never route through an env proxy
            ) as ws:
                await self._ws_handshake(ws)
                yield STREAM_CONNECTED
                async for raw in ws:
                    msg = json.loads(raw)
                    if msg.get("type") != "event" or msg.get("id") != 1:
                        continue
                    data = (msg.get("event") or {}).get("data") or {}
                    entity_id = data.get("entity_id")
                    if not isinstance(entity_id, str):
                        continue
                    new_state = data.get("new_state") or {}
                    yield StateChange(entity_id=entity_id, state=new_state.get("state"))
        except HomeAssistantError:
            raise
        except TimeoutError:
            raise HomeAssistantError("HA event stream timed out") from None
        except (OSError, websockets.exceptions.WebSocketException, ValueError) as exc:
            raise HomeAssistantError(f"HA event stream lost ({type(exc).__name__})") from None
        raise HomeAssistantError("HA event stream closed")

    async def _ws_handshake(self, ws) -> None:
        async def receive() -> dict:
            async with asyncio.timeout(self._ws_timeout):
                msg = json.loads(await ws.recv())
            if not isinstance(msg, dict):
                raise HomeAssistantError("HA sent an unexpected WebSocket message")
            return msg

        if (await receive()).get("type") != "auth_required":
            raise HomeAssistantError("HA WebSocket did not ask for auth")
        await ws.send(json.dumps({"type": "auth", "access_token": self._ws_token}))
        reply = await receive()
        if reply.get("type") == "auth_invalid":
            raise HomeAssistantError("HA rejected the token (WebSocket auth)")
        if reply.get("type") != "auth_ok":
            raise HomeAssistantError("HA WebSocket auth failed")
        await ws.send(
            json.dumps({"id": 1, "type": "subscribe_events", "event_type": "state_changed"})
        )
        reply = await receive()
        if reply.get("id") != 1 or not reply.get("success"):
            code = (reply.get("error") or {}).get("code", "unknown")
            raise HomeAssistantError(f"HA refused the event subscription ({code})")
