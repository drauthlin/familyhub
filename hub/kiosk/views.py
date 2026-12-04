from django.conf import settings
from django.shortcuts import render
from django.views.decorators.http import require_GET

from hub.core import clock
from hub.integrations.homeassistant import get_adapter
from hub.kiosk.agenda import build_today_agenda, format_time

MAX_AGENDA_ROWS = 8  # what fits at 1920x1080 without scrolling


def _context() -> dict:
    now = clock.local_now()
    agenda = build_today_agenda(get_adapter(), now)
    hm, period = format_time(now).split(" ")
    return {
        "household_name": settings.HOUSEHOLD_NAME,
        "time_zone": settings.TIME_ZONE,
        "now": now,
        "initial_hm": hm,
        "initial_period": period,
        "agenda": agenda,
        "visible_items": agenda.items[:MAX_AGENDA_ROWS],
        "hidden_count": max(0, len(agenda.items) - MAX_AGENDA_ROWS),
        "refresh_seconds": settings.KIOSK_AGENDA_REFRESH_SECONDS,
    }


@require_GET
def family_view(request):
    return render(request, "kiosk/family.html", _context())


@require_GET
def agenda_partial(request):
    """HTMX fragment: just the agenda panel, refreshed on a timer."""
    return render(request, "kiosk/family.html#agenda", _context())
