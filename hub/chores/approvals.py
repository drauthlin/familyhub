"""Approving and rejecting chores, and paying points. Every decision is audited.

All changes happen in one transaction with the completion row locked, so two
parents tapping Approve at once can't pay twice (the ledger's one-to-one link
to the completion is the second guard).
"""

from __future__ import annotations

from django.db import IntegrityError, transaction

from hub import audit
from hub.chores.models import ChoreCompletion, PointsTransaction
from hub.core import clock
from hub.profiles.models import Profile


class ApprovalError(Exception):
    pass


def pending_queue():
    return (
        ChoreCompletion.objects.filter(status=ChoreCompletion.Status.PENDING)
        .select_related("chore", "profile")
        .order_by("occurrence_date", "marked_done_at")
    )


def _pay(completion: ChoreCompletion, by: Profile | None) -> PointsTransaction:
    return PointsTransaction.objects.create(
        profile=completion.profile,
        delta=completion.chore.points,
        reason=PointsTransaction.Reason.CHORE_APPROVED,
        completion=completion,
        created_by=by,
        note=completion.chore.title,
    )


def _locked_pending(completion_id: int, parent: Profile) -> ChoreCompletion:
    if parent.is_kid:
        raise ApprovalError("Only parents can review chores.")
    completion = (
        ChoreCompletion.objects.select_for_update()
        .select_related("chore", "profile")
        .filter(pk=completion_id)
        .first()
    )
    if completion is None:
        raise ApprovalError("That chore isn't waiting anymore.")
    if completion.status != ChoreCompletion.Status.PENDING:
        raise ApprovalError("Someone already reviewed that chore.")
    if completion.profile_id == parent.pk:
        raise ApprovalError("You can't approve your own chore.")
    return completion


def approve(completion_id: int, parent: Profile, request=None) -> ChoreCompletion:
    with transaction.atomic():
        completion = _locked_pending(completion_id, parent)
        completion.status = ChoreCompletion.Status.APPROVED
        completion.reviewed_by = parent
        completion.reviewed_at = clock.now()
        completion.save(update_fields=["status", "reviewed_by", "reviewed_at", "updated_at"])
        try:
            with transaction.atomic():
                _pay(completion, parent)
        except IntegrityError as exc:  # pragma: no cover - guarded by the lock above
            raise ApprovalError("Points were already paid for that chore.") from exc
        audit.record(
            "chore.approve",
            f"Approved {completion.chore.title} for {completion.profile.display_name} "
            f"(+{completion.chore.points})",
            source="kiosk",
            actor=parent,
            target=completion,
            metadata={
                "chore": completion.chore_id,
                "kid": completion.profile.slug,
                "date": completion.occurrence_date.isoformat(),
                "points": completion.chore.points,
            },
            request=request,
        )
    return completion


def reject(completion_id: int, parent: Profile, note: str = "", request=None) -> ChoreCompletion:
    with transaction.atomic():
        completion = _locked_pending(completion_id, parent)
        completion.status = ChoreCompletion.Status.REJECTED
        completion.reviewed_by = parent
        completion.reviewed_at = clock.now()
        completion.review_note = note[:200]
        completion.save(
            update_fields=["status", "reviewed_by", "reviewed_at", "review_note", "updated_at"]
        )
        audit.record(
            "chore.reject",
            f"Sent back {completion.chore.title} for {completion.profile.display_name}",
            source="kiosk",
            actor=parent,
            target=completion,
            metadata={
                "chore": completion.chore_id,
                "kid": completion.profile.slug,
                "date": completion.occurrence_date.isoformat(),
            },
            request=request,
        )
    return completion


def auto_approve(completion: ChoreCompletion) -> None:
    """Chores that don't need a parent pay out as soon as they're marked done."""
    with transaction.atomic():
        _pay(completion, None)
