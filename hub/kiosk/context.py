"""Context shared by every full kiosk page (household, clock, night mode)."""

from django.conf import settings
from django.urls import reverse

from hub.kiosk.agenda import format_time
from hub.kiosk.night import is_night, parse_hhmm


def base_context() -> dict:
    return {
        "household_name": settings.HOUSEHOLD_NAME,
        "time_zone": settings.TIME_ZONE,
        "refresh_seconds": settings.KIOSK_AGENDA_REFRESH_SECONDS,
        "weather_refresh_seconds": settings.KIOSK_WEATHER_REFRESH_SECONDS,
    }


def screen_context(now) -> dict:
    """Clock and night-mode values shared by every full kiosk page."""
    hm, period = format_time(now).split(" ")
    return {
        "now": now,
        "initial_hm": hm,
        "initial_period": period,
        "night_start": settings.KIOSK_NIGHT_START,
        "night_end": settings.KIOSK_NIGHT_END,
        "wake_seconds": settings.KIOSK_WAKE_SECONDS,
        "live_events_url": reverse("live:events") if settings.LIVE_UPDATES else "",
        "is_night": is_night(
            now.time(),
            parse_hhmm(settings.KIOSK_NIGHT_START),
            parse_hhmm(settings.KIOSK_NIGHT_END),
        ),
    }
