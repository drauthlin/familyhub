"""Kid chore actions on the kiosk: mark a chore done for today, or undo it.

Only the person whose view is open (after their PIN) can mark their own
chores, and only for today. Approvals and points arrive in milestone 11.
"""

from __future__ import annotations

from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from hub.chores.models import Chore, ChoreCompletion
from hub.chores.schedule import chores_for, is_assigned
from hub.core import clock
from hub.kiosk.access import current_profile, kiosk_device_required


def chores_context(profile, day) -> dict:
    items = chores_for(profile, day)
    done = sum(1 for i in items if i.is_done)
    return {
        "profile": profile,
        "chores_today": items,
        "chores_done": done,
        "chores_all_done": bool(items) and done == len(items),
    }


@require_POST
@kiosk_device_required
def mark_chore(request, chore_id: int):
    profile = current_profile(request)
    if profile is None:
        return redirect("kiosk:family")
    action = request.POST.get("action")
    if action not in ("done", "undo"):
        return HttpResponseBadRequest("Unknown chore action")
    chore = get_object_or_404(Chore, pk=chore_id, is_active=True)
    now = clock.now()
    today = clock.local_now().date()
    if not is_assigned(chore, profile, today):
        return HttpResponseForbidden("That chore isn't yours today")

    existing = ChoreCompletion.objects.filter(
        chore=chore, profile=profile, occurrence_date=today
    ).first()
    if action == "done":
        status = (
            ChoreCompletion.Status.PENDING
            if chore.requires_approval
            else ChoreCompletion.Status.APPROVED
        )
        if existing is None:
            ChoreCompletion.objects.create(
                chore=chore,
                profile=profile,
                occurrence_date=today,
                status=status,
                marked_done_at=now,
            )
        elif existing.status == ChoreCompletion.Status.REJECTED:
            existing.status = status
            existing.marked_done_at = now
            existing.save(update_fields=["status", "marked_done_at", "updated_at"])
    elif existing is not None and existing.reviewed_by_id is None:
        # Undo is only possible before a parent has looked at it.
        existing.delete()

    if not request.headers.get("HX-Request"):
        return redirect("kiosk:person")
    return render(request, "chores/_my_chores.html", chores_context(profile, today))
