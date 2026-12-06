from __future__ import annotations

from datetime import date

from django.core.exceptions import ValidationError
from django.db import models

from hub.themes import calendar, registry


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


class ThemeEvent(models.Model):
    """A family event with its own look, such as the first day of school."""

    name = models.CharField(max_length=60)
    starts_on = models.DateField()
    ends_on = models.DateField(help_text="Last day it applies.")
    slug = models.CharField(max_length=40)
    repeats_yearly = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["starts_on", "id"]

    def __str__(self) -> str:
        return f"{self.name} ({self.span_label})"

    @property
    def span_label(self) -> str:
        return calendar.span_label(self.starts_on, self.ends_on, with_years=not self.repeats_yearly)

    def occurrence_on(self, day: date) -> tuple[date, date] | None:
        return calendar.event_occurrence(day, self.starts_on, self.ends_on, self.repeats_yearly)

    def clean(self) -> None:
        if self.slug and registry.get(self.slug) is None:
            raise ValidationError({"slug": "Pick one of the themes."})
        if self.starts_on and self.ends_on:
            if self.ends_on < self.starts_on:
                raise ValidationError({"ends_on": "The last day can't be before the first day."})
            if self.repeats_yearly and (self.ends_on - self.starts_on).days >= 365:
                raise ValidationError(
                    {"ends_on": "A yearly event must be shorter than a year (at most 364 days)."}
                )
