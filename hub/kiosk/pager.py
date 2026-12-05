"""The swipeable kiosk pages (milestone 15): the lazy panel fragments, and below
them the pager shell served at `/`."""

from django.http import Http404
from django.shortcuts import render
from django.views.decorators.http import require_GET

from hub.kiosk.access import kiosk_device_required
from hub.kiosk.context import base_context
from hub.kiosk.views import _week_context
from hub.lists.views import _list_context, _notes_context

# name -> (panel template, context builder). Home is rendered inline by the shell,
# so it is deliberately not here.
PANELS = {
    "week": ("kiosk/_panel_week.html", lambda request: _week_context(request)),
    "shopping": ("lists/_panel_shopping.html", lambda request: _list_context()),
    # The pager is the shared screen, so notes are read-only here (no profile).
    "notes": ("lists/_panel_notes.html", lambda request: _notes_context(request, None)),
}


@require_GET
@kiosk_device_required
def panel_view(request, name):
    """HTMX fragment: one panel's content, loaded when the shell opens."""
    entry = PANELS.get(name)
    if entry is None:
        raise Http404("Unknown panel")
    template, build_context = entry
    return render(request, template, {**base_context(), **build_context(request)})
