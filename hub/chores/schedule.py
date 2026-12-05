"""Recurrence engine: which chores happen on a day, and who does them.

Pure functions over Chore rows; nothing is stored. Rotation is deterministic:
the n-th occurrence since starts_on goes to assignee n mod len(assignees), in
profile order, so it survives restarts and needs no state.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from hub.chores.models import Chore, ChoreCompletion, weekday_bit
from hub.profiles.models import Profile


def occurs_on(chore: Chore, day: date) -> bool:
    if not chore.is_active or day < chore.starts_on:
        return False
    if chore.ends_on and day > chore.ends_on:
        return False
    if chore.recurrence == Chore.Recurrence.ONCE:
        return day == chore.starts_on
    if chore.recurrence == Chore.Recurrence.DAILY:
        return True
    return bool(chore.weekdays & weekday_bit(day))


def occurrence_index(chore: Chore, day: date) -> int:
    """How many occurrences came before `day` (0 for the first). Assumes occurs_on."""
    days = (day - chore.starts_on).days
    if chore.recurrence != Chore.Recurrence.WEEKLY:
        return days if chore.recurrence == Chore.Recurrence.DAILY else 0
    per_week = bin(chore.weekdays).count("1")
    full_weeks, rest = divmod(days, 7)
    count = full_weeks * per_week
    start = chore.starts_on.weekday()
    for offset in range(rest):
        if chore.weekdays & (1 << ((start + offset) % 7)):
            count += 1
    return count


def assignees_on(chore: Chore, day: date) -> list[Profile]:
    """Who does this chore on `day`: everyone, or one person when it rotates."""
    if not occurs_on(chore, day):
        return []
    people = [p for p in chore.assignees.all() if p.is_active]
    if not people:
        return []
    if chore.rotation:
        return [people[occurrence_index(chore, day) % len(people)]]
    return people


@dataclass
class ChoreToday:
    chore: Chore
    day: date
    completion: ChoreCompletion | None

    @property
    def is_done(self) -> bool:
        return self.completion is not None and self.completion.status != "rejected"

    @property
    def status(self) -> str:
        return self.completion.status if self.completion else "todo"


def chores_for(profile: Profile, day: date) -> list[ChoreToday]:
    """The chores `profile` has on `day`, with any completion already recorded."""
    chores = (
        Chore.objects.filter(is_active=True, assignees=profile)
        .prefetch_related("assignees")
        .distinct()
    )
    mine = [c for c in chores if profile in assignees_on(c, day)]
    done = {
        c.chore_id: c
        for c in ChoreCompletion.objects.filter(
            profile=profile, occurrence_date=day, chore__in=mine
        )
    }
    return [ChoreToday(c, day, done.get(c.pk)) for c in mine]


def is_assigned(chore: Chore, profile: Profile, day: date) -> bool:
    return profile in assignees_on(chore, day)
