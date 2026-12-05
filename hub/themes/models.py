from __future__ import annotations

from datetime import date

from django.db import models


class ThemeOverride(models.Model):
    """The household's manual theme choice. Always the one row with pk=1."""

    slug = models.CharField(max_length=40)
    ends_on = models.DateField(null=True, blank=True, help_text="Last day it applies.")
    set_by = models.CharField(max_length=150, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        until = f" until {self.ends_on}" if self.ends_on else ""
        return f"Theme override: {self.slug}{until}"

    def is_active_on(self, day: date) -> bool:
        return self.ends_on is None or day <= self.ends_on

    @classmethod
    def current(cls) -> ThemeOverride | None:
        return cls.objects.filter(pk=1).first()

    @classmethod
    def set(cls, slug: str, ends_on: date | None, by: str) -> ThemeOverride:
        row, _ = cls.objects.update_or_create(
            pk=1, defaults={"slug": slug, "ends_on": ends_on, "set_by": by}
        )
        return row

    @classmethod
    def clear(cls) -> bool:
        deleted, _ = cls.objects.filter(pk=1).delete()
        return bool(deleted)
