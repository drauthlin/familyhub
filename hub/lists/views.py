"""Lists on the kiosk (ADR 0003).

Shopping list: stored in an HA to-do entity. No PIN: anyone at the family view
can add or check off items. Items are addressed by UID, and every change
re-reads the list from HA, so the kiosk always shows what HA has.

Family notes: stored locally. Anyone can read the board; writing, pinning and
removing need a person's view (after their PIN) so every note has an author.
"""

from __future__ import annotations

import logging

from django.conf import settings
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from hub.core import clock
from hub.integrations.homeassistant import HomeAssistantError, get_adapter
from hub.kiosk.access import current_profile, idle_limit_seconds, kiosk_device_required
from hub.kiosk.context import base_context, screen_context
from hub.lists.models import EXPIRY_CHOICES, MAX_NOTE_LENGTH, Note, expiry_date
from hub.live.bus import publish_on_commit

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


@require_http_methods(["GET", "POST"])
@kiosk_device_required
def shopping_items(request):
    """GET: the items panel (live refresh). POST: add / check / uncheck / remove / clear."""
    if request.method == "GET":
        return render(request, "lists/_panel_shopping.html#items", _list_context())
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
    else:
        if not message:
            publish_on_commit("shopping")

    if not request.headers.get("HX-Request"):
        return redirect("lists:shopping")
    return render(request, "lists/_panel_shopping.html#list", _list_context(message, draft))


# --- Family notes (local, ADR 0003) --------------------------------------------------


def _notes_context(request, profile, form_error: str = "", draft: str = "") -> dict:
    today = clock.local_now().date()
    notes = list(Note.objects.current(today))
    for note in notes:
        note.removable = note.can_remove(profile)
    return {
        "notes": notes,
        "profile": profile,
        "can_pin": Note.can_pin(profile),
        "expiry_choices": EXPIRY_CHOICES,
        "max_length": MAX_NOTE_LENGTH,
        "form_error": form_error,
        "draft": draft,
    }


@require_GET
@kiosk_device_required
def notes_view(request):
    """The notes board. Anyone can read; writing needs a person's view (PIN)."""
    profile = current_profile(request)
    now = clock.local_now()
    context = {**base_context(), **screen_context(now), **_notes_context(request, profile)}
    if profile:
        context["idle_seconds"] = idle_limit_seconds(profile)
    return render(request, "lists/notes.html", context)


@require_GET
@kiosk_device_required
def notes_preview(request):
    """HTMX fragment for the family view's notes strip."""
    notes = Note.objects.preview(clock.local_now().date())
    return render(request, "lists/_notes_preview.html", {"preview_notes": notes})


@require_http_methods(["GET", "POST"])
@kiosk_device_required
def notes_action(request):
    if request.method == "GET":
        # Live refresh of the cards; must not keep an idle session alive.
        profile = current_profile(request, touch=False)
        return render(request, "lists/_panel_notes.html#cards", _notes_context(request, profile))
    profile = current_profile(request)
    if profile is None:
        return redirect("lists:notes")
    action = request.POST.get("action", "")
    form_error = draft = ""

    if action == "add":
        text = " ".join(request.POST.get("text", "").split())
        expiry = request.POST.get("expiry", "week")
        if expiry not in dict(EXPIRY_CHOICES):
            return HttpResponseBadRequest("Unknown expiry")
        if not text:
            form_error = "Write something first."
        elif len(text) > MAX_NOTE_LENGTH:
            form_error = f"Keep it under {MAX_NOTE_LENGTH} letters."
            draft = text[:MAX_NOTE_LENGTH]
        else:
            Note.objects.create(
                author=profile,
                text=text,
                expires_on=expiry_date(expiry, clock.local_now().date()),
                pinned=Note.can_pin(profile) and request.POST.get("pinned") == "on",
            )
    elif action in ("remove", "pin", "unpin"):
        note_id = request.POST.get("note", "")
        note = Note.objects.filter(pk=note_id).first() if note_id.isdigit() else None
        if note is None:
            return HttpResponseBadRequest("Unknown note")
        if action == "remove":
            if not note.can_remove(profile):
                return HttpResponseForbidden("Only the author or a parent can remove this note")
            note.delete()
        else:
            if not Note.can_pin(profile):
                return HttpResponseForbidden("Only parents can pin notes")
            note.pinned = action == "pin"
            note.save(update_fields=["pinned", "updated_at"])
    else:
        return HttpResponseBadRequest("Unknown note action")
    if not form_error:
        publish_on_commit("notes")

    if not request.headers.get("HX-Request"):
        return redirect("lists:notes")
    return render(
        request,
        "lists/_panel_notes.html#board",
        _notes_context(request, profile, form_error, draft),
    )
