"""Live updates (milestone 13): bus, SSE stream, HA event stream, panel refreshes."""

import asyncio
import json
import threading

import pytest
from django.test import AsyncClient
from websockets.asyncio.server import serve

from hub.integrations import homeassistant
from hub.integrations.ha_live import LiveHomeAssistant, websocket_url
from hub.integrations.homeassistant import (
    STREAM_CONNECTED,
    HomeAssistantError,
    StateChange,
)
from hub.live import ha_stream
from hub.live.bus import Broker, TooManySubscribers, broker
from hub.live.views import event_stream

TOKEN = "super-secret-token"


def run(coro):
    return asyncio.run(asyncio.wait_for(coro, timeout=5))


class Recorder:
    """Collect everything a broker publishes."""

    def __init__(self):
        self.topics: list[str] = []

    def publish(self, *topics):
        self.topics.extend(topics)


@pytest.fixture
def published(monkeypatch):
    rec = Recorder()
    monkeypatch.setattr(broker, "publish", rec.publish)
    # Tests run inside a transaction that never commits: run on_commit hooks now.
    monkeypatch.setattr("hub.live.bus.transaction.on_commit", lambda fn, *a, **k: fn())
    return rec.topics


# --- Bus -------------------------------------------------------------------------------


def test_publish_reaches_every_subscriber_and_coalesces():
    async def scenario():
        b = Broker()
        one, two = b.subscribe(), b.subscribe()
        b.publish("shopping")
        b.publish("shopping", "notes")
        assert await one.wait(1) == {"shopping", "notes"}
        assert await two.wait(1) == {"shopping", "notes"}
        assert await one.wait(0.05) == set()  # nothing new: a heartbeat tick
        b.unsubscribe(one)
        b.unsubscribe(two)
        assert b.subscriber_count == 0

    run(scenario())


def test_publish_from_another_thread():
    async def scenario():
        b = Broker()
        sub = b.subscribe()
        t = threading.Thread(target=b.publish, args=("points",))
        t.start()
        t.join()
        assert await sub.wait(1) == {"points"}

    run(scenario())


def test_unknown_topic_is_refused():
    with pytest.raises(ValueError):
        Broker().publish("passwords")


def test_subscriber_limit():
    async def scenario():
        b = Broker(max_subscribers=1)
        b.subscribe()
        with pytest.raises(TooManySubscribers):
            b.subscribe()

    run(scenario())


# --- SSE stream ------------------------------------------------------------------------


def test_event_stream_frames():
    async def scenario():
        b = Broker()
        stream = event_stream(b, heartbeat=0.05)
        assert (await anext(stream)).startswith("retry: 5000\nevent: hello")
        assert b.subscriber_count == 1
        assert await anext(stream) == ": keep-alive\n\n"
        b.publish("weather", "calendar")
        frames = [await anext(stream), await anext(stream)]
        assert frames == ["event: calendar\ndata: {}\n\n", "event: weather\ndata: {}\n\n"]
        await stream.aclose()
        assert b.subscriber_count == 0  # leaving unsubscribes

    run(scenario())


def test_event_stream_when_full_tells_client_to_back_off():
    async def scenario():
        b = Broker(max_subscribers=0)
        frames = [frame async for frame in event_stream(b, heartbeat=1)]
        assert frames == ["retry: 60000\nevent: busy\ndata: {}\n\n"]

    run(scenario())


def test_sse_endpoint_streams_topics():
    async def scenario():
        response = await AsyncClient().get("/live/events")
        assert response.status_code == 200
        assert response["Content-Type"] == "text/event-stream"
        assert response["Cache-Control"] == "no-cache"
        content = response.streaming_content
        assert "event: hello" in (await anext(content)).decode()
        broker.publish("shopping")
        assert (await anext(content)).decode() == "event: shopping\ndata: {}\n\n"
        await content.aclose()

    run(scenario())
    assert broker.subscriber_count == 0


@pytest.mark.django_db
def test_sse_endpoint_needs_enrolled_screen(client, settings):
    settings.KIOSK_REQUIRE_DEVICE = True
    assert client.get("/live/events").status_code == 403


def test_sse_endpoint_off_switch(client, settings):
    settings.LIVE_UPDATES = False
    assert client.get("/live/events").status_code == 404


# --- HA event stream -> topics -----------------------------------------------------------


def test_topic_for(settings):
    settings.SHOPPING_LIST_ENTITY = "todo.groceries"
    settings.HA_WEATHER_ENTITY = "weather.forecast_home"
    assert ha_stream.topic_for("todo.groceries") == "shopping"
    assert ha_stream.topic_for("weather.forecast_home") == "weather"
    assert ha_stream.topic_for("calendar.family") == "calendar"
    assert ha_stream.topic_for("light.kitchen") is None
    assert ha_stream.topic_for("todo.other_list") is None


def test_listener_forwards_mock_changes():
    """Mock to-do changes flow through the listener to the broker."""
    adapter = homeassistant.get_adapter()
    rec = Recorder()

    async def scenario():
        task = asyncio.create_task(ha_stream.run_listener(rec))
        while ha_stream.status.state != "connected":
            await asyncio.sleep(0.01)
        assert rec.topics == ["calendar", "weather", "shopping"]  # catch-up on connect
        rec.topics.clear()
        # A view thread changes the list; the mock emits todo.shopping_list.
        await asyncio.to_thread(adapter.add_todo_item, "todo.shopping_list", "Oat milk")
        await asyncio.to_thread(adapter.emit_state_change, "light.kitchen", "on")
        await asyncio.to_thread(adapter.emit_state_change, "calendar.family", "on")
        while len(rec.topics) < 2:
            await asyncio.sleep(0.01)
        task.cancel()
        return rec.topics

    assert run(scenario()) == ["shopping", "calendar"]


def test_listener_reconnects_with_backoff(monkeypatch):
    attempts = []

    class Flaky:
        async def watch_state_changes(self):
            attempts.append(1)
            if len(attempts) < 3:
                raise HomeAssistantError("HA event stream lost (ConnectionRefusedError)")
            yield STREAM_CONNECTED
            yield StateChange("todo.shopping_list", "3")

    monkeypatch.setattr(ha_stream, "get_adapter", lambda: Flaky())
    delays = []
    rec = Recorder()

    async def fake_sleep(seconds):
        delays.append(seconds)
        if len(delays) >= 3:
            raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        run(ha_stream.run_listener(rec, sleep=fake_sleep))
    assert delays == [1.0, 2.0, 1.0]  # backs off, then resets after connecting
    assert rec.topics[-1] == "shopping"
    assert ha_stream.status.detail == "stream ended"


# --- Live adapter WebSocket protocol (fake HA server on localhost) ---------------------


def fake_ha(auth_ok=True, subscribe_ok=True, events=()):
    async def handler(ws):
        await ws.send(json.dumps({"type": "auth_required", "ha_version": "2026.12.0"}))
        auth = json.loads(await ws.recv())
        if auth != {"type": "auth", "access_token": TOKEN} or not auth_ok:
            await ws.send(json.dumps({"type": "auth_invalid", "message": "Invalid access token"}))
            return
        await ws.send(json.dumps({"type": "auth_ok", "ha_version": "2026.12.0"}))
        sub = json.loads(await ws.recv())
        assert sub == {"id": 1, "type": "subscribe_events", "event_type": "state_changed"}
        if not subscribe_ok:
            await ws.send(
                json.dumps(
                    {"id": 1, "type": "result", "success": False, "error": {"code": "unauthorized"}}
                )
            )
            return
        await ws.send(json.dumps({"id": 1, "type": "result", "success": True, "result": None}))
        for entity_id, state in events:
            data = {"entity_id": entity_id, "new_state": {"entity_id": entity_id, "state": state}}
            await ws.send(
                json.dumps(
                    {
                        "id": 1,
                        "type": "event",
                        "event": {"event_type": "state_changed", "data": data},
                    }
                )
            )
        await ws.send(json.dumps({"id": 2, "type": "pong"}))  # unrelated message: ignored

    return handler


async def collect(handler, token=TOKEN):
    async with serve(handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        adapter = LiveHomeAssistant(f"http://127.0.0.1:{port}", token, timeout=2)
        seen = []
        try:
            async for change in adapter.watch_state_changes():
                seen.append(change)
        except HomeAssistantError as exc:
            return seen, str(exc)
        finally:
            adapter.close()
        return seen, None


def test_live_stream_yields_state_changes():
    events = [("todo.shopping_list", "4"), ("weather.home", "rainy")]
    seen, error = run(collect(fake_ha(events=events)))
    assert seen == [STREAM_CONNECTED, StateChange("todo.shopping_list", "4"),
                    StateChange("weather.home", "rainy")]  # fmt: skip
    assert error is not None and "event stream" in error  # server closed: caller reconnects
    assert TOKEN not in error


def test_live_stream_bad_token():
    seen, error = run(collect(fake_ha(), token="wrong-token"))
    assert seen == []
    assert error == "HA rejected the token (WebSocket auth)"


def test_live_stream_refused_subscription():
    seen, error = run(collect(fake_ha(subscribe_ok=False)))
    assert error == "HA refused the event subscription (unauthorized)"


def test_live_stream_unreachable_never_leaks_token():
    async def scenario():
        adapter = LiveHomeAssistant("http://127.0.0.1:9", TOKEN, timeout=1)
        with pytest.raises(HomeAssistantError) as info:
            async for _ in adapter.watch_state_changes():
                pass
        adapter.close()
        return str(info.value)

    message = run(scenario())
    assert message.startswith("HA event stream")
    assert TOKEN not in message


def test_websocket_url():
    assert websocket_url("http://192.168.20.11:8123/") == "ws://192.168.20.11:8123/api/websocket"
    assert websocket_url("https://ha.home.arpa") == "wss://ha.home.arpa/api/websocket"
    with pytest.raises(HomeAssistantError):
        websocket_url("192.168.20.11:8123")


# --- Views publish topics; panels can refresh themselves ---------------------------------


@pytest.mark.django_db
def test_shopping_changes_publish(client, published):
    client.post("/lists/shopping/items", {"action": "add", "item": "Oat milk"}, HTTP_HX_REQUEST="1")
    assert published == ["shopping"]
    published.clear()
    client.post("/lists/shopping/items", {"action": "add", "item": "  "}, HTTP_HX_REQUEST="1")
    assert published == []  # nothing changed


@pytest.mark.django_db
def test_shopping_items_panel_refresh(client):
    response = client.get("/lists/shopping/items")
    html = response.content.decode()
    assert response.status_code == 200
    assert 'id="shopping-items"' in html
    assert 'data-live="shopping"' in html
    assert "Add an item" not in html  # the input row is not replaced while typing


@pytest.mark.django_db
def test_shopping_items_panel_offline(client):
    homeassistant.get_adapter().offline = True
    assert "offline" in client.get("/lists/shopping/items").content.decode()


@pytest.mark.usefixtures("household", "frozen_now")
def test_notes_publish_and_refresh_does_not_extend_session(client, published):
    client.post("/kiosk/pin/brian", {"pin": "1234"})
    client.post(
        "/lists/notes/items", {"action": "add", "text": "Bring library books", "expiry": "day"}
    )
    assert published == ["notes"]
    last_seen = client.session["kiosk_last_seen"]
    response = client.get("/lists/notes/items")
    assert "Bring library books" in response.content.decode()
    assert 'data-live="notes"' in response.content.decode()
    assert client.session["kiosk_last_seen"] == last_seen


@pytest.mark.usefixtures("household", "frozen_now")
def test_points_publish_and_people_row(client, published):
    from hub.chores.models import PointsTransaction
    from hub.profiles.models import Profile

    PointsTransaction.objects.create(
        profile=Profile.objects.get(slug="brian"),
        delta=5,
        reason=PointsTransaction.Reason.MANUAL_ADJUST,
        note="Helped with groceries",
    )
    assert published == ["points"]
    html = client.get("/kiosk/people").content.decode()
    assert 'data-live="points"' in html
    assert "⭐ 5" in html


@pytest.mark.usefixtures("household", "frozen_now")
def test_creating_an_event_publishes_calendar(client, published):
    client.post("/kiosk/pin/scott", {"pin": "1234"})
    client.post(
        "/me/event",
        {
            "title": "Pizza night",
            "calendar": "calendar.family",
            "day": "2026-12-04",
            "start": "18:00",
            "end": "19:00",
        },
    )
    assert "calendar" in published


@pytest.mark.usefixtures("household", "frozen_now")
def test_pages_wire_up_live_updates(client, settings):
    html = client.get("/").content.decode()
    assert 'data-live-url="/live/events"' in html
    assert "js/live.js" in html
    for topic in ("calendar", "weather", "notes", "points"):
        assert f'data-live="{topic}"' in html
    assert 'data-live="calendar"' in client.get("/week").content.decode()
    assert 'data-live="shopping"' in client.get("/lists/shopping").content.decode()

    settings.LIVE_UPDATES = False
    html = client.get("/").content.decode()
    assert "data-live-url" not in html
    assert "js/live.js" not in html
