from datetime import datetime, time

import pytest

from hub.integrations import homeassistant
from hub.integrations.ha_mock import MockHomeAssistant
from hub.integrations.homeassistant import WeatherNow
from hub.kiosk.night import is_night, parse_hhmm
from hub.kiosk.weather import build_weather_tile

from .conftest import NY

# --- Weather tile ------------------------------------------------------------


pytestmark = pytest.mark.usefixtures("household")


def test_weather_tile_from_mock():
    tile = build_weather_tile(MockHomeAssistant(), "weather.home")
    assert tile.icon == "⛅"
    assert tile.label == "Partly cloudy"
    assert tile.temperature == "41°"
    assert tile.high_low == "H 46° · L 33°"
    assert tile.precip == "20% rain"


def test_weather_missing_entity_or_offline_is_none():
    assert build_weather_tile(MockHomeAssistant(), "weather.nowhere") is None
    assert build_weather_tile(MockHomeAssistant(offline=True), "weather.home") is None


def test_weather_unknown_condition_and_sparse_fields():
    class Odd(MockHomeAssistant):
        def get_weather(self, entity_id):
            return WeatherNow(condition="volcanic-ash", temperature=-3.6, unit="°F")

    tile = build_weather_tile(Odd(), "weather.home")
    assert tile.icon == "🌡️"
    assert tile.label == "volcanic ash"
    assert tile.temperature == "-4°"
    assert tile.high_low == "" and tile.precip == ""


# --- Night window ------------------------------------------------------------

NIGHT = (time(21, 0), time(6, 0))


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (time(20, 59), False),
        (time(21, 0), True),
        (time(23, 30), True),
        (time(0, 0), True),
        (time(5, 59), True),
        (time(6, 0), False),
        (time(12, 0), False),
    ],
)
def test_night_window_crossing_midnight(now, expected):
    assert is_night(now, *NIGHT) is expected


def test_night_window_same_day_and_disabled():
    assert is_night(time(14, 0), time(13, 0), time(15, 0))
    assert not is_night(time(16, 0), time(13, 0), time(15, 0))
    assert not is_night(time(22, 0), time(21, 0), time(21, 0))  # start == end disables


def test_parse_hhmm():
    assert parse_hhmm(" 21:00 ") == time(21, 0)
    assert parse_hhmm("6:05") == time(6, 5)


# --- Views -------------------------------------------------------------------


def freeze(monkeypatch, moment):
    monkeypatch.setattr("hub.core.clock.now", lambda: moment)


def test_family_view_shows_weather(client, frozen_now):
    html = client.get("/").content.decode()
    assert 'id="weather"' in html
    assert "41°" in html and "Partly cloudy" in html
    assert "H 46° · L 33° · 20% rain" in html
    assert 'hx-get="/kiosk/weather"' in html
    assert 'hx-trigger="every 600s, live"' in html


def test_weather_partial_is_a_fragment(client, frozen_now):
    html = client.get("/kiosk/weather").content.decode()
    assert "<html" not in html
    assert 'id="weather"' in html and "41°" in html
    assert 'id="agenda"' not in html


def test_weather_unavailable_does_not_break_page(client, frozen_now, monkeypatch):
    monkeypatch.setattr(homeassistant, "_mock_singleton", MockHomeAssistant(offline=True))
    response = client.get("/")
    assert response.status_code == 200
    assert "Weather unavailable" in response.content.decode()


def test_day_view_is_not_dimmed(client, frozen_now):  # 10:30 AM
    html = client.get("/").content.decode()
    assert '<body class="kiosk"' in html
    assert "data-night-overlay" in html
    assert 'data-night-start="21:00"' in html and 'data-night-end="06:00"' in html
    assert 'data-wake-seconds="60"' in html


def test_night_view_starts_dimmed(client, monkeypatch):
    freeze(monkeypatch, datetime(2026, 12, 2, 22, 15, tzinfo=NY))
    assert '<body class="kiosk is-night"' in client.get("/").content.decode()


def test_night_window_is_configurable(client, monkeypatch, settings):
    settings.KIOSK_NIGHT_START = "10:00"
    settings.KIOSK_NIGHT_END = "11:00"
    freeze(monkeypatch, datetime(2026, 12, 2, 10, 30, tzinfo=NY))
    html = client.get("/").content.decode()
    assert '<body class="kiosk is-night"' in html
    assert 'data-night-start="10:00"' in html
