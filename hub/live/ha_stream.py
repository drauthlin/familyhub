"""Listens to Home Assistant's event stream and turns entity changes into topics.

One listener task per process, started by the first SSE client. It reconnects with
backoff when HA drops, and keeps running while the server runs.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from django.conf import settings

from hub.integrations.homeassistant import STREAM_CONNECTED, HomeAssistantError, get_adapter
from hub.live.bus import Broker, broker

log = logging.getLogger(__name__)

BACKOFF_START = 1.0
BACKOFF_MAX = 60.0


def topic_for(entity_id: str) -> str | None:
    """Which screen topic an HA entity feeds, if any.

    Calendar entities only change state when an event starts or ends, so new
    events made in Google still show up through the agenda's timer; this just
    makes most changes appear sooner.
    """
    if entity_id == settings.SHOPPING_LIST_ENTITY:
        return "shopping"
    if entity_id == settings.HA_WEATHER_ENTITY:
        return "weather"
    if entity_id.startswith("calendar."):
        return "calendar"
    return None


@dataclass
class ListenerStatus:
    state: str = "off"  # off | connecting | connected | reconnecting
    detail: str = ""


status = ListenerStatus()
_task: asyncio.Task | None = None


async def run_listener(target: Broker = broker, sleep=asyncio.sleep) -> None:
    """Forward HA state changes to `target`, forever."""
    delay = BACKOFF_START
    while True:
        status.state, status.detail = "connecting", ""
        try:
            adapter = get_adapter()
            async for change in adapter.watch_state_changes():
                if status.state != "connected":
                    status.state = "connected"
                    delay = BACKOFF_START
                    # Anything may have changed while we were away.
                    target.publish("calendar", "weather", "shopping")
                if change == STREAM_CONNECTED:
                    continue
                topic = topic_for(change.entity_id)
                if topic:
                    target.publish(topic)
            status.detail = "stream ended"
        except HomeAssistantError as exc:
            status.detail = str(exc)
            log.warning("HA event stream: %s; retrying in %.0fs", exc, delay)
        status.state = "reconnecting"
        await sleep(delay)
        delay = min(delay * 2, BACKOFF_MAX)


def ensure_started() -> None:
    """Start the listener on the running loop, once. Call from async code."""
    global _task
    if not settings.LIVE_HA_EVENTS:
        return
    if _task is None or _task.done():
        _task = asyncio.get_running_loop().create_task(run_listener(), name="ha-event-listener")


def status_payload() -> dict:
    return {"state": status.state, "detail": status.detail}
