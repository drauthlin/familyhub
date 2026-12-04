"""Interim person directory for colors and names.

Until the Profile model lands (milestone 4), the kiosk reads the household from
the people fixture. Milestone 4 replaces `person_directory()` with a query on
Profile; callers do not change.
"""

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path

PEOPLE_FILE = Path(__file__).resolve().parent.parent / "integrations" / "fixtures" / "people.json"


@dataclass(frozen=True)
class Person:
    slug: str
    name: str
    color: str
    avatar: str
    calendar: str | None


@dataclass(frozen=True)
class Directory:
    people: tuple[Person, ...]
    family_color: str

    def by_name(self, name: str) -> Person | None:
        wanted = name.strip().casefold()
        return next((p for p in self.people if p.name.casefold() == wanted), None)

    def by_calendar(self, entity_id: str) -> Person | None:
        return next((p for p in self.people if p.calendar == entity_id), None)


@cache
def person_directory() -> Directory:
    data = json.loads(PEOPLE_FILE.read_text(encoding="utf-8"))
    people = tuple(
        Person(
            slug=p["slug"],
            name=p["name"],
            color=p["color"],
            avatar=p["avatar"],
            calendar=p.get("calendar"),
        )
        for p in data["people"]
    )
    return Directory(people=people, family_color=data["family_color"])
