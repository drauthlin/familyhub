"""The swipeable kiosk pages (milestone 15): the pager shell served at `/` and the
lazy panel fragments it loads."""

from django.http import Http404
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from hub.core import clock
from hub.kiosk.access import end_session, kiosk_device_required
from hub.kiosk.context import base_context, screen_context
from hub.kiosk.views import _agenda_context, _weather_context, _week_context, _with_balances
from hub.lists.models import Note
from hub.lists.views import _list_context, _notes_context
from hub.profiles.models import Profile

PAGER_IDLE_SECONDS = 300  # the pager slides back to Home after this long untouched

# name -> (panel template, context builder). Home is rendered inline by the shell,
# so it is deliberately not here.
PANELS = {
    "week": ("kiosk/_panel_week.html", lambda request: _week_context(request)),
    "shopping": ("lists/_panel_shopping.html", lambda request: _list_context()),
    # The pager is the shared screen, so notes are read-only here (no profile).
    "notes": ("lists/_panel_notes.html", lambda request: _notes_context(request, None)),
}


def _tabs() -> list[dict]:
    """The four pages in swipe order. `url` is the standalone page (no-JS fallback)."""
    return [
        {
            "name": "home",
            "label": "Home",
            "icon": "🏠",
            "css": "family-view",
            "url": reverse("kiosk:family"),
        },
        {
            "name": "week",
            "label": "Week",
            "icon": "📅",
            "css": "week-view",
            "url": reverse("kiosk:week"),
        },
        {
            "name": "shopping",
            "label": "Shopping",
            "icon": "🛒",
            "css": "list-view",
            "url": reverse("lists:shopping"),
        },
        {
            "name": "notes",
            "label": "Notes",
            "icon": "📝",
            "css": "list-view",
            "url": reverse("lists:notes"),
        },
    ]


@require_GET
@never_cache  # back/forward must reach the server so a stale person session ends
@kiosk_device_required
def pager_view(request):
    end_session(request)  # the shared screen is always the family view
    now = clock.local_now()
    context = {
        **base_context(),
        **screen_context(now),
        **_agenda_context(now),
        **_weather_context(),
        "profiles": _with_balances(Profile.objects.filter(is_active=True)),
        "preview_notes": Note.objects.preview(now.date()),
        "tabs": _tabs(),
        "pager_idle_seconds": PAGER_IDLE_SECONDS,
    }
    return render(request, "kiosk/pager.html", context)


@require_GET
@kiosk_device_required
def panel_view(request, name):
    """HTMX fragment: one panel's content, loaded when the shell opens."""
    entry = PANELS.get(name)
    if entry is None:
        raise Http404("Unknown panel")
    template, build_context = entry
    return render(request, template, {**base_context(), **build_context(request)})
