from django.conf import settings
from django.shortcuts import render
from django.views.decorators.http import require_GET

from hub.core import clock
from hub.integrations.homeassistant import get_adapter
from hub.kiosk.agenda import build_today_agenda, format_time
from hub.kiosk.night import is_night, parse_hhmm
from hub.kiosk.weather import build_weather_tile

MAX_AGENDA_ROWS = 8  # what fits at 1920x1080 without scrolling


def _base_context() -> dict:
    return {
        "household_name": settings.HOUSEHOLD_NAME,
        "time_zone": settings.TIME_ZONE,
        "refresh_seconds": settings.KIOSK_AGENDA_REFRESH_SECONDS,
        "weather_refresh_seconds": settings.KIOSK_WEATHER_REFRESH_SECONDS,
    }


def _agenda_context(now) -> dict:
    agenda = build_today_agenda(get_adapter(), now)
    return {
        "agenda": agenda,
        "visible_items": agenda.items[:MAX_AGENDA_ROWS],
        "hidden_count": max(0, len(agenda.items) - MAX_AGENDA_ROWS),
    }


def _weather_context() -> dict:
    return {"weather": build_weather_tile(get_adapter(), settings.HA_WEATHER_ENTITY)}


@require_GET
def family_view(request):
    now = clock.local_now()
    hm, period = format_time(now).split(" ")
    night_start = parse_hhmm(settings.KIOSK_NIGHT_START)
    night_end = parse_hhmm(settings.KIOSK_NIGHT_END)
    context = {
        **_base_context(),
        **_agenda_context(now),
        **_weather_context(),
        "now": now,
        "initial_hm": hm,
        "initial_period": period,
        "night_start": settings.KIOSK_NIGHT_START,
        "night_end": settings.KIOSK_NIGHT_END,
        "wake_seconds": settings.KIOSK_WAKE_SECONDS,
        "is_night": is_night(now.time(), night_start, night_end),
    }
    return render(request, "kiosk/family.html", context)


@require_GET
def agenda_partial(request):
    """HTMX fragment: just the agenda panel, refreshed on a timer."""
    context = {**_base_context(), **_agenda_context(clock.local_now())}
    return render(request, "kiosk/family.html#agenda", context)


@require_GET
def weather_partial(request):
    """HTMX fragment: just the weather tile, refreshed on a slower timer."""
    context = {**_base_context(), **_weather_context()}
    return render(request, "kiosk/family.html#weather", context)
