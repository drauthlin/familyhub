"""People and events that change the household theme for a day (M16 stage C).

Reads the database; the date rules themselves live in `calendar` (pure functions).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from hub.profiles.models import Profile
from hub.themes import calendar, registry
from hub.themes.models import ThemeEvent
from hub.themes.registry import Theme


def first_name(profile) -> str:
    """The first word of the display name: the greeting never uses surnames."""
    parts = profile.display_name.split()
    return parts[0] if parts else profile.display_name


def join_names(names: list[str]) -> str:
    """Join as: Brian / Aiden and Brian / Aiden, Brian and Tempe."""
    if len(names) <= 2:
        return " and ".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def birthday_names(today: date) -> list[str]:
    """First names of everyone with a birthday today who a parent opted in."""
    people = Profile.objects.filter(is_active=True, show_birthday=True, birthday__isnull=False)
    return [first_name(p) for p in people if calendar.has_birthday(today, p.birthday)]


@dataclass(frozen=True)
class EventMatch:
    event: ThemeEvent
    theme: Theme
    start: date  # this occurrence's first and last day
    end: date


def event_today(today: date) -> EventMatch | None:
    """The event that gives today its look: the earliest start wins, then the older event.

    Events whose theme is no longer in the registry are skipped.
    """
    best: tuple[tuple[date, int], EventMatch] | None = None
    for event in ThemeEvent.objects.all():
        theme = registry.get(event.slug)
        span = event.occurrence_on(today)
        if theme is None or span is None:
            continue
        key = (span[0], event.pk)
        if best is None or key < best[0]:
            best = (key, EventMatch(event, theme, span[0], span[1]))
    return best[1] if best else None
