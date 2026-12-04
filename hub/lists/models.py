"""Family notes (ADR 0003: local, not in HA)."""

from __future__ import annotations

from datetime import date, timedelta

from django.db import models
from django.db.models import Q

from hub.profiles.models import Profile

MAX_NOTE_LENGTH = 200

# How long a new note stays up. Keys are what the form sends.
EXPIRY_CHOICES = [
    ("day", "Today only"),
    ("week", "1 week"),
    ("month", "1 month"),
    ("keep", "Until removed"),
]


def expiry_date(choice: str, today: date) -> date | None:
    """The last day a note shows, or None to keep it until someone removes it."""
    return {
        "day": today,
        "week": today + timedelta(days=7),
        "month": today + timedelta(days=30),
    }.get(choice)


class NoteQuerySet(models.QuerySet):
    def current(self, today: date):
        """Notes still showing today: pinned first, then newest."""
        return (
            self.filter(Q(expires_on__isnull=True) | Q(expires_on__gte=today))
            .select_related("author")
            .order_by("-pinned", "-created_at")
        )

    def preview(self, today: date, count: int = 3) -> list[Note]:
        """The few notes shown on the family view."""
        return list(self.current(today)[:count])


class Note(models.Model):
    author = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="notes")
    text = models.CharField(max_length=MAX_NOTE_LENGTH)
    pinned = models.BooleanField(default=False, help_text="Pinned notes show first.")
    expires_on = models.DateField(
        null=True, blank=True, help_text="Last day the note shows. Empty: until removed."
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = NoteQuerySet.as_manager()

    class Meta:
        ordering = ["-pinned", "-created_at"]

    def __str__(self) -> str:
        return f"{self.author.display_name}: {self.text[:40]}"

    def can_remove(self, profile: Profile | None) -> bool:
        """Authors remove their own notes; parents can remove any."""
        return profile is not None and (profile.pk == self.author_id or not profile.is_kid)

    @staticmethod
    def can_pin(profile: Profile | None) -> bool:
        return profile is not None and not profile.is_kid
