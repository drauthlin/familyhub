"""Weather tile data for the kiosk, read from an HA weather entity via the adapter."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from hub.integrations.homeassistant import HomeAssistantAdapter, HomeAssistantError

log = logging.getLogger(__name__)

# HA weather conditions: https://developers.home-assistant.io/docs/core/entity/weather
CONDITIONS: dict[str, tuple[str, str]] = {
    "clear-night": ("🌙", "Clear"),
    "cloudy": ("☁️", "Cloudy"),
    "exceptional": ("⚠️", "Severe weather"),
    "fog": ("🌫️", "Foggy"),
    "hail": ("🧊", "Hail"),
    "lightning": ("🌩️", "Thunderstorms"),
    "lightning-rainy": ("⛈️", "Storms"),
    "partlycloudy": ("⛅", "Partly cloudy"),
    "pouring": ("🌧️", "Pouring rain"),
    "rainy": ("🌦️", "Rainy"),
    "snowy": ("❄️", "Snowy"),
    "snowy-rainy": ("🌨️", "Sleet"),
    "sunny": ("☀️", "Sunny"),
    "windy": ("💨", "Windy"),
    "windy-variant": ("💨", "Windy and cloudy"),
}


@dataclass(frozen=True)
class WeatherTile:
    icon: str
    label: str
    temperature: str  # "41°"
    high_low: str  # "H 46° · L 33°" or ""
    precip: str  # "20% rain" or ""


def _deg(value: float | None) -> str:
    return f"{round(value)}°" if value is not None else ""


def build_weather_tile(adapter: HomeAssistantAdapter, entity_id: str) -> WeatherTile | None:
    """Return the tile, or None when HA or the entity is unavailable."""
    try:
        weather = adapter.get_weather(entity_id)
    except HomeAssistantError as exc:
        log.warning("Weather unavailable: %s", exc)
        return None
    if weather is None:
        return None

    icon, label = CONDITIONS.get(weather.condition, ("🌡️", weather.condition.replace("-", " ")))
    parts = []
    if weather.high is not None:
        parts.append(f"H {_deg(weather.high)}")
    if weather.low is not None:
        parts.append(f"L {_deg(weather.low)}")
    return WeatherTile(
        icon=icon,
        label=label,
        temperature=_deg(weather.temperature),
        high_low=" · ".join(parts),
        precip=f"{weather.precip_chance}% rain" if weather.precip_chance else "",
    )
