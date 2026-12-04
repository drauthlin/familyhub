"""Person directory for names and colors, backed by Profile."""

from dataclasses import dataclass
from pathlib import Path

PEOPLE_FILE = Path(__file__).resolve().parent.parent / "integrations" / "fixtures" / "people.json"

FAMILY_COLOR = "#475569"  # shared/family events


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
    family_color: str = FAMILY_COLOR

    def by_name(self, name: str) -> Person | None:
        wanted = name.strip().casefold()
        return next((p for p in self.people if p.name.casefold() == wanted), None)

    def by_calendar(self, entity_id: str) -> Person | None:
        return next((p for p in self.people if p.calendar == entity_id), None)


def person_directory() -> Directory:
    from hub.profiles.models import Profile

    people = tuple(
        Person(
            slug=p.slug,
            name=p.display_name,
            color=p.color,
            avatar=p.avatar,
            calendar=p.calendar_entity or None,
        )
        for p in Profile.objects.filter(is_active=True)
    )
    return Directory(people=people)
