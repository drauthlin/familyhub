"""Kid chore actions on the kiosk: mark a chore done for today, or undo it.

Only the person whose view is open (after their PIN) can mark their own
chores, and only for today. Parents review them in the approval queue
(hub.chores.approvals); chores that don't need approval pay out at once.
"""

from __future__ import annotations

from django.db import transaction
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from hub.chores.approvals import ApprovalError, approve, auto_approve, pending_queue, reject
from hub.chores.models import Chore, ChoreCompletion, PointsTransaction
from hub.chores.schedule import chores_for, is_assigned
from hub.core import clock
from hub.kiosk.access import current_profile, idle_limit_seconds, kiosk_device_required
from hub.kiosk.context import base_context, screen_context


def chores_context(profile, day) -> dict:
    items = chores_for(profile, day)
    done = sum(1 for i in items if i.is_done)
    return {
        "profile": profile,
        "chores_today": items,
        "chores_done": done,
        "chores_all_done": bool(items) and done == len(items),
        "points_balance": PointsTransaction.objects.balance_for(profile),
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
        needs_parent = chore.requires_approval
        status = ChoreCompletion.Status.PENDING if needs_parent else ChoreCompletion.Status.APPROVED
        with transaction.atomic():
            if existing is None:
                completion = ChoreCompletion.objects.create(
                    chore=chore,
                    profile=profile,
                    occurrence_date=today,
                    status=status,
                    marked_done_at=now,
                )
            elif existing.status == ChoreCompletion.Status.REJECTED:
                completion = existing
                completion.status = status
                completion.marked_done_at = now
                completion.reviewed_by = None
                completion.reviewed_at = None
                completion.review_note = ""
                completion.save()
            else:
                completion = None  # already done: a double tap changes nothing
            if completion is not None and not needs_parent:
                auto_approve(completion)
    elif existing is not None and existing.status == ChoreCompletion.Status.PENDING:
        # Undo is only possible while it's waiting for a parent (no points paid yet).
        existing.delete()

    if not request.headers.get("HX-Request"):
        return redirect("kiosk:person")
    return render(request, "chores/_my_chores.html", chores_context(profile, today))


# --- Parent approval queue --------------------------------------------------------


def _parent_or_none(request):
    profile = current_profile(request)
    return profile if profile is not None and not profile.is_kid else None


def _queue_context(message: str = "") -> dict:
    queue = list(pending_queue())
    return {"queue": queue, "message": message, "balances": PointsTransaction.objects.balances()}


@require_GET
@kiosk_device_required
def approvals_view(request):
    profile = current_profile(request)
    if profile is None:
        return redirect("kiosk:family")
    if profile.is_kid:
        return HttpResponseForbidden("Only parents can review chores")
    now = clock.local_now()
    context = {
        **base_context(),
        **screen_context(now),
        "profile": profile,
        "idle_seconds": idle_limit_seconds(profile),
        **_queue_context(),
    }
    return render(request, "chores/approvals.html", context)


@require_POST
@kiosk_device_required
def approvals_action(request):
    parent = _parent_or_none(request)
    if parent is None:
        if current_profile(request) is None:
            return redirect("kiosk:family")
        return HttpResponseForbidden("Only parents can review chores")
    action = request.POST.get("action")
    message = ""
    try:
        if action == "approve_all":
            ids = [c.pk for c in pending_queue() if c.profile_id != parent.pk]
            for completion_id in ids:
                approve(completion_id, parent, request=request)
            message = f"Approved {len(ids)}."
        elif action in ("approve", "reject"):
            raw = request.POST.get("completion", "")
            if not raw.isdigit():
                return HttpResponseBadRequest("Unknown chore")
            if action == "approve":
                approve(int(raw), parent, request=request)
            else:
                reject(int(raw), parent, note=request.POST.get("note", ""), request=request)
        else:
            return HttpResponseBadRequest("Unknown approval action")
    except ApprovalError as exc:
        message = str(exc)

    if not request.headers.get("HX-Request"):
        return redirect("chores:approvals")
    return render(request, "chores/approvals.html#queue", _queue_context(message))
