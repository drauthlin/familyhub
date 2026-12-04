"""Shopping list on the kiosk, stored in an HA to-do entity (ADR 0003).

No PIN: anyone at the family view can add or check off items. Items are
addressed by UID. Every change re-reads the list from HA, so the kiosk always
shows what HA has.
"""

from __future__ import annotations

import logging

from django.conf import settings
from django.http import HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from hub.core import clock
from hub.integrations.homeassistant import HomeAssistantError, get_adapter
from hub.kiosk.access import kiosk_device_required
from hub.kiosk.views import base_context, screen_context

log = logging.getLogger(__name__)

MAX_ITEM_LENGTH = 60
# One-tap adds for the things the household buys most (no typing on the kiosk).
QUICK_ITEMS = ["Milk", "Eggs", "Bread", "Bananas", "Apples", "Cheese", "Yogurt", "Cereal"]
OFFLINE = "The shopping list is offline right now. Try again in a minute."


def _list_context(message: str = "", draft: str = "") -> dict:
    adapter = get_adapter()
    try:
        items = adapter.get_todo_items(settings.SHOPPING_LIST_ENTITY)
    except HomeAssistantError as exc:
        log.warning("Shopping list unavailable: %s", exc)
        return {"offline": True, "open_items": [], "done_items": [], "message": message}
    open_items = [i for i in items if i.status != "completed"]
    on_list = {i.summary.casefold() for i in open_items}
    return {
        "offline": False,
        "open_items": open_items,
        "quick_items": [q for q in QUICK_ITEMS if q.casefold() not in on_list],
        "done_items": [i for i in items if i.status == "completed"],
        "message": message,
        "draft": draft,
        "max_length": MAX_ITEM_LENGTH,
    }


@require_GET
@kiosk_device_required
def shopping_view(request):
    now = clock.local_now()
    context = {**base_context(), **screen_context(now), **_list_context()}
    return render(request, "lists/shopping.html", context)


@require_http_methods(["POST"])
@kiosk_device_required
def shopping_items(request):
    """One endpoint for add / check / uncheck / remove / clear. Returns the list partial."""
    action = request.POST.get("action", "")
    uid = request.POST.get("uid", "")
    entity = settings.SHOPPING_LIST_ENTITY
    adapter = get_adapter()
    message = ""
    draft = ""
    try:
        if action == "add":
            text = " ".join(request.POST.get("item", "").split())
            if not text:
                message = "Type something to add."
            elif len(text) > MAX_ITEM_LENGTH:
                message = f"Keep it under {MAX_ITEM_LENGTH} letters."
                draft = text
            else:
                adapter.add_todo_item(entity, text)
        elif action in ("check", "uncheck") and uid:
            status = "completed" if action == "check" else "needs_action"
            adapter.set_todo_status(entity, uid, status)
        elif action == "remove" and uid:
            adapter.remove_todo_item(entity, uid)
        elif action == "clear":
            adapter.remove_completed_todo_items(entity)
        else:
            return HttpResponseBadRequest("Unknown list action")
    except HomeAssistantError as exc:
        log.warning("Shopping list %s failed: %s", action, exc)
        message = "Couldn't update the list. Please try again."

    if not request.headers.get("HX-Request"):
        return redirect("lists:shopping")
    return render(request, "lists/shopping.html#list", _list_context(message, draft))
