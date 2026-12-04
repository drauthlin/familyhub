"""Contract tests for the live HA adapter. No network: httpx.MockTransport serves
HA-shaped JSON from tests/ha_responses/."""

import json
import logging
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from django.core.exceptions import ImproperlyConfigured

from hub.integrations import homeassistant
from hub.integrations.ha_live import LiveHomeAssistant
from hub.integrations.homeassistant import HomeAssistantError, NewEvent, get_adapter
from hub.kiosk.agenda import build_today_agenda

from .conftest import FROZEN_NOW, NY

RESPONSES = Path(__file__).parent / "ha_responses"
TOKEN = "test-token-abc123-never-print-me"  # noqa: S105
DAY_START = datetime(2026, 12, 2, tzinfo=NY)
DAY_END = DAY_START + timedelta(days=1)


def load(name):
    return json.loads((RESPONSES / name).read_text(encoding="utf-8"))


class FakeHA:
    """Routes requests like HA's REST API and records what was asked."""

    def __init__(self, overrides=None):
        self.requests: list[httpx.Request] = []
        self.overrides = overrides or {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if path in self.overrides:
            result = self.overrides[path]
            if isinstance(result, Exception):
                raise result
            return result
        if request.headers.get("authorization") != f"Bearer {TOKEN}":
            return httpx.Response(401, text="401: Unauthorized")
        routes = {
            "/api/": "api_root.json",
            "/api/calendars": "calendars.json",
            "/api/calendars/calendar.family": "events_family.json",
            "/api/calendars/calendar.scott": "events_scott.json",
            "/api/states/weather.home": "state_weather.json",
            "/api/services/weather/get_forecasts": "forecast_daily.json",
            "/api/services/todo/get_items": "todo_get_items.json",
        }
        if path in routes:
            return httpx.Response(200, json=load(routes[path]))
        if path.startswith("/api/services/") and request.method == "POST":
            return httpx.Response(200, json=[])  # HA returns the changed states
        return httpx.Response(404, json={"message": "Entity not found."})


def make(fake=None, token=TOKEN):
    fake = fake or FakeHA()
    adapter = LiveHomeAssistant(
        "http://ha.test:8123/", token, timeout=1.0, transport=httpx.MockTransport(fake)
    )
    return adapter, fake


# --- Requests ----------------------------------------------------------------


def test_sends_bearer_token_and_iso_window():
    ha, fake = make()
    ha.get_events(["calendar.family"], DAY_START, DAY_END)
    req = fake.requests[-1]
    assert req.headers["authorization"] == f"Bearer {TOKEN}"
    assert req.url.host == "ha.test" and req.url.port == 8123
    assert req.url.params["start"] == "2026-12-02T00:00:00-05:00"
    assert req.url.params["end"] == "2026-12-03T00:00:00-05:00"


def test_weather_forecast_uses_return_response():
    ha, fake = make()
    ha.get_weather("weather.home")
    post = next(r for r in fake.requests if r.method == "POST")
    assert post.url.path == "/api/services/weather/get_forecasts"
    assert "return_response" in str(post.url)
    assert json.loads(post.content) == {"entity_id": "weather.home", "type": "daily"}


# --- Parsing -----------------------------------------------------------------


def test_health_ok():
    ha, _ = make()
    health = ha.health()
    assert health.ok and health.mode == "live" and health.detail == "API running."


def test_list_calendars():
    ha, _ = make()
    assert [c.entity_id for c in ha.list_calendars()] == ["calendar.family", "calendar.scott"]


def test_events_parse_all_day_and_timed():
    ha, _ = make()
    events = {e.summary: e for e in ha.get_events(["calendar.family"], DAY_START, DAY_END)}
    early = events["Early release from school"]
    assert early.all_day and early.start == date(2026, 12, 2) and early.end == date(2026, 12, 3)
    assert early.uid == "abc123@google.com"
    call = events["Camp Quest board call"]
    assert not call.all_day
    assert call.start == datetime(2026, 12, 2, 19, 0, tzinfo=NY)
    assert call.description == "Zoom link in invite" and call.location == ""
    assert events["Dentist [Tempe]"].location == "Main St Dental"


def test_utc_offsets_are_preserved():
    ha, _ = make()
    (one_on_one,) = ha.get_events(["calendar.scott"], DAY_START, DAY_END)
    assert one_on_one.start.astimezone(NY).hour == 9  # 14:30 UTC = 9:30 AM Eastern


def test_weather_combines_state_and_forecast():
    ha, _ = make()
    weather = ha.get_weather("weather.home")
    assert weather.condition == "partlycloudy"
    assert weather.temperature == 41.2 and weather.unit == "°F"
    assert (weather.high, weather.low, weather.precip_chance) == (46.0, 33.0, 20)


def test_weather_without_forecast_still_shows_current():
    fake = FakeHA({"/api/services/weather/get_forecasts": httpx.Response(400)})
    ha, _ = make(fake)
    weather = ha.get_weather("weather.home")
    assert weather.temperature == 41.2 and weather.high is None


def test_unknown_or_unavailable_weather_is_none():
    ha, _ = make()
    assert ha.get_weather("weather.nowhere") is None
    unavailable = httpx.Response(
        200, json={"entity_id": "weather.home", "state": "unavailable", "attributes": {}}
    )
    ha, _ = make(FakeHA({"/api/states/weather.home": unavailable}))
    assert ha.get_weather("weather.home") is None


@pytest.mark.usefixtures("household")
def test_agenda_end_to_end_through_live_adapter():
    ha, _ = make()
    agenda = build_today_agenda(ha, FROZEN_NOW)
    assert agenda.error is None
    assert [i.summary for i in agenda.items] == [
        "Early release from school",
        "1:1",
        "Dentist",
        "Camp Quest board call",
    ]
    assert next(i for i in agenda.items if i.summary == "Dentist").who == "Tempe"


# --- Failures ----------------------------------------------------------------


def test_one_bad_calendar_is_skipped():
    fake = FakeHA({"/api/calendars/calendar.scott": httpx.Response(500)})
    ha, _ = make(fake)
    events = ha.get_events(["calendar.family", "calendar.scott"], DAY_START, DAY_END)
    assert {e.calendar_id for e in events} == {"calendar.family"}


def test_all_calendars_failing_raises():
    fake = FakeHA({"/api/calendars/calendar.family": httpx.ConnectError("refused")})
    ha, _ = make(fake)
    with pytest.raises(HomeAssistantError, match="No calendars"):
        ha.get_events(["calendar.family"], DAY_START, DAY_END)


def test_timeout_and_connection_errors_become_ha_errors():
    ha, _ = make(FakeHA({"/api/calendars": httpx.ReadTimeout("slow")}))
    with pytest.raises(HomeAssistantError, match="timed out"):
        ha.list_calendars()
    ha, _ = make(FakeHA({"/api/calendars": httpx.ConnectError("refused")}))
    with pytest.raises(HomeAssistantError, match="unreachable"):
        ha.list_calendars()


def test_bad_token_is_reported_without_leaking_it():
    ha, _ = make(token="wrong-token-xyz")  # noqa: S106
    health = ha.health()
    assert not health.ok and "401" in health.detail
    assert "wrong-token-xyz" not in health.detail
    with pytest.raises(HomeAssistantError) as excinfo:
        ha.list_calendars()
    assert "wrong-token-xyz" not in str(excinfo.value)


def test_token_never_logged(caplog):
    caplog.set_level(logging.DEBUG)
    fake = FakeHA({"/api/calendars/calendar.scott": httpx.Response(500)})
    ha, _ = make(fake)
    ha.get_events(["calendar.family", "calendar.scott"], DAY_START, DAY_END)
    ha.health()
    assert caplog.records  # the skipped calendar was logged
    assert TOKEN not in caplog.text


def test_invalid_json_is_an_ha_error():
    ha, _ = make(FakeHA({"/api/calendars": httpx.Response(200, text="<html>proxy</html>")}))
    with pytest.raises(HomeAssistantError, match="invalid JSON"):
        ha.list_calendars()


def test_missing_token_refused():
    with pytest.raises(HomeAssistantError):
        LiveHomeAssistant("http://ha.test:8123", "")


def test_create_timed_event_posts_service_call():
    ha, fake = make()
    start = datetime(2026, 12, 5, 16, 0, tzinfo=NY)
    event = NewEvent("Soccer [Brian]", start, start + timedelta(hours=1), location="Field 3")
    ha.create_event("calendar.family", event)
    (request,) = fake.requests
    assert request.method == "POST"
    assert request.url.path == "/api/services/calendar/create_event"
    assert json.loads(request.content) == {
        "entity_id": "calendar.family",
        "summary": "Soccer [Brian]",
        "start_date_time": "2026-12-05T16:00:00-05:00",
        "end_date_time": "2026-12-05T17:00:00-05:00",
        "location": "Field 3",
    }


def test_create_all_day_event_uses_dates_with_exclusive_end():
    ha, fake = make()
    ha.create_event("calendar.scott", NewEvent("Day off", date(2026, 12, 7), date(2026, 12, 8)))
    body = json.loads(fake.requests[0].content)
    assert body == {
        "entity_id": "calendar.scott",
        "summary": "Day off",
        "start_date": "2026-12-07",
        "end_date": "2026-12-08",
    }


def test_create_event_error_is_reported():
    fake = FakeHA({"/api/services/calendar/create_event": httpx.Response(400, text="bad")})
    ha, _ = make(fake)
    with pytest.raises(HomeAssistantError):
        ha.create_event("calendar.family", NewEvent("x", DAY_START, DAY_END))


def test_get_todo_items_parses_service_response():
    ha, fake = make()
    items = ha.get_todo_items("todo.shopping_list")
    request = fake.requests[0]
    assert request.url.path == "/api/services/todo/get_items"
    assert "return_response" in str(request.url)
    assert json.loads(request.content) == {
        "entity_id": "todo.shopping_list",
        "status": ["needs_action", "completed"],
    }
    assert [(i.uid, i.summary, i.status) for i in items] == [
        ("a1b2c3", "Milk", "needs_action"),
        ("d4e5f6", "Eggs", "completed"),
        ("0789ab", "Birthday candles", "needs_action"),
    ]
    assert items[2].description == "For Tempe" and items[2].due == date(2026, 12, 10)


def test_get_todo_items_missing_list_is_an_error():
    ha, _ = make()
    with pytest.raises(HomeAssistantError, match="no items"):
        ha.get_todo_items("todo.nope")


@pytest.mark.parametrize(
    ("call", "service", "body"),
    [
        (
            lambda ha: ha.add_todo_item("todo.shopping_list", "Tea"),
            "add_item",
            {"entity_id": "todo.shopping_list", "item": "Tea"},
        ),
        (
            lambda ha: ha.set_todo_status("todo.shopping_list", "a1b2c3", "completed"),
            "update_item",
            {"entity_id": "todo.shopping_list", "item": "a1b2c3", "status": "completed"},
        ),
        (
            lambda ha: ha.remove_todo_item("todo.shopping_list", "a1b2c3"),
            "remove_item",
            {"entity_id": "todo.shopping_list", "item": "a1b2c3"},
        ),
        (
            lambda ha: ha.remove_completed_todo_items("todo.shopping_list"),
            "remove_completed_items",
            {"entity_id": "todo.shopping_list"},
        ),
    ],
)
def test_todo_writes_post_service_calls(call, service, body):
    ha, fake = make()
    call(ha)
    (request,) = fake.requests
    assert request.method == "POST"
    assert request.url.path == f"/api/services/todo/{service}"
    assert json.loads(request.content) == body


def test_service_calls_not_available_yet():
    ha, fake = make()
    with pytest.raises(HomeAssistantError, match="Phase 3"):
        ha.call_service("switch", "turn_off", {})
    assert fake.requests == []  # nothing was sent


# --- get_adapter wiring ------------------------------------------------------


def test_get_adapter_live_requires_token(settings):
    settings.HA_MODE = "live"
    settings.HA_TOKEN = ""
    homeassistant.reset_adapter()
    with pytest.raises(ImproperlyConfigured, match="HA_TOKEN"):
        get_adapter()


def test_get_adapter_live_builds_client(settings):
    settings.HA_MODE = "live"
    settings.HA_TOKEN = TOKEN
    settings.HA_URL = "http://ha.test:8123"
    homeassistant.reset_adapter()
    adapter = get_adapter()
    assert isinstance(adapter, LiveHomeAssistant)
    assert get_adapter() is adapter
    homeassistant.reset_adapter()
