"""Chores and completions (Phase 2 plan, section 4). Stored locally, not in HA.

Occurrences are computed from each chore's rules (hub.chores.schedule); no
rows are generated ahead of time. A ChoreCompletion records that someone did
one occurrence. Approvals and points arrive in milestone 11.
"""

from __future__ import annotations

from datetime import date

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from hub.live.bus import publish_on_commit
from hub.profiles.models import Profile

WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
ALL_WEEKDAYS = 0b1111111


def weekday_bit(day: date) -> int:
    """Mon=1, Tue=2, ... Sun=64."""
    return 1 << day.weekday()


def weekdays_mask(indexes) -> int:
    """[0, 3] (Mon, Thu) -> 0b1001."""
    mask = 0
    for i in indexes:
        if not 0 <= int(i) <= 6:
            raise ValueError(f"weekday index out of range: {i}")
        mask |= 1 << int(i)
    return mask


class Chore(models.Model):
    class Recurrence(models.TextChoices):
        ONCE = "once", "Once"
        DAILY = "daily", "Every day"
        WEEKLY = "weekly", "On certain weekdays"

    title = models.CharField(max_length=80)
    description = models.CharField(max_length=200, blank=True)
    icon = models.CharField(max_length=8, default="✅", help_text="An emoji.")
    points = models.PositiveSmallIntegerField(
        default=1, validators=[MinValueValidator(1), MaxValueValidator(100)]
    )
    assignees = models.ManyToManyField(Profile, related_name="chores")
    rotation = models.BooleanField(
        default=False,
        help_text="Take turns, one person per occurrence. Off: everyone does it.",
    )
    recurrence = models.CharField(
        max_length=10, choices=Recurrence.choices, default=Recurrence.DAILY
    )
    weekdays = models.PositiveSmallIntegerField(
        default=0,
        validators=[MaxValueValidator(ALL_WEEKDAYS)],
        help_text="Weekly chores: Mon=1 Tue=2 Wed=4 Thu=8 Fri=16 Sat=32 Sun=64.",
    )
    due_time = models.TimeField(null=True, blank=True)
    starts_on = models.DateField(default=date.today)
    ends_on = models.DateField(null=True, blank=True)
    requires_approval = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        Profile,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        limit_choices_to={"role": Profile.Role.PARENT},
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["due_time", "title"]

    def __str__(self) -> str:
        return f"{self.icon} {self.title}"

    def clean(self):
        if self.recurrence == self.Recurrence.WEEKLY and not self.weekdays:
            # Not tied to the field: forms show weekdays as day checkboxes.
            raise ValidationError("Pick at least one weekday.")
        if self.ends_on and self.ends_on < self.starts_on:
            raise ValidationError({"ends_on": "The end date is before the start date."})

    @property
    def weekday_labels(self) -> list[str]:
        return [name for i, name in enumerate(WEEKDAY_NAMES) if self.weekdays & (1 << i)]


class ChoreCompletion(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for a parent"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Not yet"

    chore = models.ForeignKey(Chore, on_delete=models.CASCADE, related_name="completions")
    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="completions")
    occurrence_date = models.DateField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    marked_done_at = models.DateTimeField()
    reviewed_by = models.ForeignKey(
        Profile, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["chore", "profile", "occurrence_date"], name="one_completion_per_occurrence"
            )
        ]
        ordering = ["-occurrence_date", "-marked_done_at"]

    def __str__(self) -> str:
        return f"{self.chore.title} · {self.profile.display_name} · {self.occurrence_date}"


class LedgerError(Exception):
    pass


class PointsQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise LedgerError("The points ledger is append-only. Add a correcting entry instead.")

    def delete(self):
        raise LedgerError("The points ledger is append-only. Add a correcting entry instead.")

    def balances(self) -> dict[int, int]:
        """{profile_id: balance} for everyone with at least one entry."""
        return {
            row["profile"]: row["total"]
            for row in self.values("profile").annotate(total=models.Sum("delta"))
        }

    def balance_for(self, profile: Profile) -> int:
        return self.filter(profile=profile).aggregate(total=models.Sum("delta"))["total"] or 0


class PointsTransaction(models.Model):
    """Append-only points ledger. A balance is the sum of a person's entries."""

    class Reason(models.TextChoices):
        CHORE_APPROVED = "chore_approved", "Chore approved"
        MANUAL_ADJUST = "manual_adjust", "Adjusted by a parent"
        REDEEMED = "redeemed", "Redeemed"

    profile = models.ForeignKey(Profile, on_delete=models.PROTECT, related_name="points")
    delta = models.IntegerField()
    reason = models.CharField(max_length=20, choices=Reason.choices)
    completion = models.OneToOneField(
        ChoreCompletion,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="points_entry",
        help_text="The approved chore this paid for (one entry per completion).",
    )
    created_by = models.ForeignKey(
        Profile, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = PointsQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=~models.Q(delta=0), name="points_delta_not_zero")
        ]

    def __str__(self) -> str:
        return f"{self.profile.display_name} {self.delta:+d} ({self.get_reason_display()})"

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise LedgerError("The points ledger is append-only.")
        super().save(*args, **kwargs)
        publish_on_commit("points")  # balances on the family view

    def delete(self, *args, **kwargs):
        raise LedgerError("The points ledger is append-only.")
