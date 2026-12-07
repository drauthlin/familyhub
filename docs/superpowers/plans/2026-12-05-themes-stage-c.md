# M16 Stage C: Birthdays and Family Events Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** On a person's birthday (if a parent opted them in) the household theme becomes a Birthday theme with a first-name greeting on the family view, and parents can add family events (first day of school, Camp Quest week) that give the screens their own look for a date range, optionally every year.

**Architecture:** Two new `Profile` fields (`birthday`, `show_birthday`) and a new `ThemeEvent` model. Pure date rules (birthday matching with the Feb 29 rule, event windows that repeat yearly and span year ends) go in `hub/themes/calendar.py`. A small DB-reading module `hub/themes/personal.py` finds today's birthday names and the winning event. `resolver._resolve` gets two new steps between the manual override and the holiday rule, and `Resolved` gains a `greeting`. The family-view template shows the greeting; `/kiosk/theme` and `theme.js` learn about it so a screen that goes from one birthday straight to another still refreshes. Parents set a birthday from a new page under People and manage events in an Events section on the Themes page.

**Tech Stack:** Django 6.1 server-rendered templates, pytest-django against the mock HA adapter (`HA_MODE=mock`), ruff (line length 100), Docker (image COPYs code, no bind mount, so run tests with `docker compose run --rm --build web pytest -q`).

Spec: [2026-12-05-themes-design.md](../specs/2026-12-05-themes-design.md), section "Stage C". Stages A and B are merged; this plan builds on branch `m16b-person-themes` (so it must be opened after stage B merges, or stacked on it).

## Global Constraints

- Resolution order for the household, highest first: manual override, **a shown birthday**, **a `ThemeEvent`** (earliest start wins a tie), holiday, season. A person's own chosen theme (stage B) still wins on their own view. A 30-second preview still wins over everything.
- Only profiles with `show_birthday` count (opt-in per person, default off, set by a parent on the People page). Inactive profiles and profiles without a `birthday` never count.
- The greeting uses **first names only** ("Happy birthday Brian"; two birthdays on one day name both). **Nothing about age is shown anywhere** (no year, no "turns N"), and the audit log never stores the date.
- The Birthday theme passes the registry readability tests (text 7:1 on every surface including derived ones, muted 4.5:1, accent 3:1 on bg and panel, ink `#04111d` on accent 4.5:1). Its motif characters are added to the secular allowlist in `tests/test_themes_registry.py` (exactly `🎂🎈🎉`), no religious symbols.
- `ThemeEvent` changes are audit-logged (`theme.event_add`, `theme.event_delete`) with the parent as actor via `hub.audit.record`; so is a birthday change (`profile.birthday`). Views use `parent_required`.
- Event validation: the theme slug must exist in the registry, the last day is not before the first day, the name is at most 60 characters, a yearly event lasts at most 364 days. Yearly matching handles Feb 29 (kept on Feb 28 in non-leap years) and year-spanning ranges (Dec 28 to Jan 3). Yearly matching is by month and day; non-repeating events match exact dates.
- `Resolved.reason` reads well on the Themes page: `Birthday: Brian`, `Event: Camp Quest week (Jul 14–20)`.
- Per-person colors (`--who`) never change with a theme. Touch targets at least 56px. Night mode still dims over any theme. No new dependency, no new outbound call, no new CSS variables.
- ruff: line length 100; rules E, F, I, UP, B, DJ, S, SIM. Container `ruff format` does not change host files: hand-format, and check with `docker compose run --rm --build web ruff check hub tests config && docker compose run --rm web ruff format --check hub tests config` (never run ruff on `.`: it trips on scratch files in `.superpowers`). When a call spans several lines, end it with a trailing comma (ruff format keeps it exploded).
- Migrations are hand-written and must match the models exactly; `tests/test_themes_resolver.py::test_migrations_are_up_to_date` (runs `makemigrations --check`) is the guard.
- Commit messages end with: `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
- Branch: `m16c-birthdays-events`.

## Decisions made while planning (mention in the PR)

- The Birthday theme has `kind="event"`, a new kind. `Theme.kid_ok` is `kind in ("default", "season")`, so kids do not see it in their picker (a kid could otherwise sit on party colors all year) while parents see it in the household and personal pickers. Its label on the Themes page is "Special day".
- A birthday on Feb 29 is celebrated on Feb 28 in non-leap years.
- Only the month and day of `birthday` are used, but the parent form takes a full date (a date field is the simplest accurate input). The year is never rendered on a screen or written to the audit log.
- Superseded: the full-date birthday form was replaced by month and day selects (see the themes follow-ups PR); only the month and day are stored.
- `ThemeEvent.repeats_yearly` defaults to on (the form checkbox starts checked).
- A tie between events with the same start is broken by the lower id (the older event).
- Events with an unknown theme slug (a removed theme) are skipped, like an unknown override slug.
- No edit UI for events (add and delete only), as in the spec.

## File Structure

Create:
- `hub/profiles/migrations/0003_profile_birthday.py`
- `hub/themes/migrations/0002_themeevent.py`
- `hub/themes/personal.py` (birthday names and today's event, reads the database)
- `hub/parents/templates/parents/birthday_form.html`
- `tests/test_themes_birthday_calendar.py`, `tests/test_theme_events_model.py`, `tests/test_themes_personal.py`, `tests/test_themes_birthday_render.py`, `tests/test_parent_birthdays.py`, `tests/test_parent_theme_events.py`

Modify:
- `hub/profiles/models.py` (two fields)
- `hub/themes/models.py` (`ThemeEvent`)
- `hub/themes/calendar.py` (`span_label`, `anniversary`, `has_birthday`, `event_occurrence`; `Window.label` reuses `span_label`)
- `hub/themes/registry.py` (Birthday theme, `event` kind label)
- `hub/themes/resolver.py` (birthday and event steps, `Resolved.greeting`)
- `hub/themes/views.py` (`/kiosk/theme` adds `greeting` when there is one)
- `templates/base.html` (`data-theme-greeting`), `hub/kiosk/templates/kiosk/_panel_home.html` (greeting), `static/js/theme.js`, `static/css/kiosk.css`
- `hub/parents/forms.py`, `hub/parents/views.py`, `hub/parents/urls.py`, `hub/parents/templates/parents/people.html`, `hub/parents/templates/parents/themes.html`
- `tests/test_themes_registry.py` (allowlist, theme list, kinds)
- `README.md`, `docs/phase2-plan.md`

---

### Task 1: Data model and date rules

**Files:**
- Modify: `hub/profiles/models.py`, `hub/themes/models.py`, `hub/themes/calendar.py`
- Create: `hub/profiles/migrations/0003_profile_birthday.py`, `hub/themes/migrations/0002_themeevent.py`
- Test: `tests/test_themes_birthday_calendar.py`, `tests/test_theme_events_model.py`

**Interfaces:**
- Consumes (stage A/B): `hub.themes.calendar.Window`, `hub.themes.registry.get`, `Profile` as in `hub/profiles/models.py`.
- Produces:
  - `Profile.birthday: date | None`, `Profile.show_birthday: bool` (default `False`).
  - `ThemeEvent(name, starts_on, ends_on, slug, repeats_yearly=True, created_at)`, ordered by `starts_on, id`; `ThemeEvent.clean()` (validation above); `ThemeEvent.occurrence_on(day) -> tuple[date, date] | None`; `ThemeEvent.span_label -> str` (for example `"Jul 14–20"`).
  - `calendar.span_label(start: date, end: date) -> str`; `calendar.anniversary(year, month, day) -> date`; `calendar.has_birthday(day: date, birthday: date) -> bool`; `calendar.event_occurrence(day, start, end, repeats) -> tuple[date, date] | None` (the occurrence of the event that contains `day`: for a yearly event the dates in the matching year, else the event's own dates).

- [ ] **Step 1: Write the failing calendar tests**

Create `tests/test_themes_birthday_calendar.py`:

```python
"""Birthday and event date rules (M16 stage C). Pure functions, no database."""

from datetime import date

import pytest

from hub.themes import calendar as cal

CAMP = (date(2026, 7, 14), date(2026, 7, 20))
BREAK = (date(2026, 12, 28), date(2027, 1, 3))  # spans a year end
LEAP_DAY = (date(2028, 2, 29), date(2028, 2, 29))


@pytest.mark.parametrize(
    ("year", "expected"),
    [
        (2027, date(2027, 2, 28)),
        (2028, date(2028, 2, 29)),
        (2000, date(2000, 2, 29)),
        (2100, date(2100, 2, 28)),
    ],
)
def test_feb_29_falls_on_feb_28_in_non_leap_years(year, expected):
    assert cal.anniversary(year, 2, 29) == expected


def test_other_days_are_unchanged():
    assert cal.anniversary(2027, 12, 2) == date(2027, 12, 2)
    assert cal.anniversary(2027, 2, 28) == date(2027, 2, 28)


def test_a_birthday_falls_on_its_month_and_day():
    born = date(2014, 12, 2)
    assert cal.has_birthday(date(2026, 12, 2), born)
    assert cal.has_birthday(date(2014, 12, 2), born)
    assert not cal.has_birthday(date(2026, 12, 3), born)
    assert not cal.has_birthday(date(2026, 11, 2), born)


def test_a_leap_day_birthday_is_kept_on_feb_28_in_other_years():
    born = date(2016, 2, 29)
    assert cal.has_birthday(date(2027, 2, 28), born)
    assert not cal.has_birthday(date(2027, 3, 1), born)
    assert cal.has_birthday(date(2028, 2, 29), born)
    assert not cal.has_birthday(date(2028, 2, 28), born)


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2026, 7, 14), CAMP),
        (date(2026, 7, 20), CAMP),
        (date(2026, 7, 13), None),
        (date(2026, 7, 21), None),
        (date(2027, 7, 15), None),  # does not repeat
    ],
)
def test_a_one_time_event_matches_its_exact_dates(day, expected):
    assert cal.event_occurrence(day, *CAMP, repeats=False) == expected


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2026, 7, 14), CAMP),
        (date(2027, 7, 15), (date(2027, 7, 14), date(2027, 7, 20))),
        (date(2031, 7, 20), (date(2031, 7, 14), date(2031, 7, 20))),
        (date(2027, 7, 21), None),
        (date(2027, 7, 13), None),
        (date(2025, 7, 15), None),  # before the event first happened
    ],
)
def test_a_yearly_event_matches_month_and_day_windows(day, expected):
    assert cal.event_occurrence(day, *CAMP, repeats=True) == expected


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2026, 12, 28), BREAK),
        (date(2027, 1, 2), BREAK),
        (date(2027, 1, 3), BREAK),
        (date(2027, 1, 4), None),
        (date(2026, 12, 27), None),
        (date(2027, 12, 31), (date(2027, 12, 28), date(2028, 1, 3))),
        (date(2028, 1, 3), (date(2027, 12, 28), date(2028, 1, 3))),
        (date(2028, 1, 4), None),
    ],
)
def test_a_yearly_event_can_span_the_new_year(day, expected):
    assert cal.event_occurrence(day, *BREAK, repeats=True) == expected


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2028, 2, 29), LEAP_DAY),
        (date(2029, 2, 28), (date(2029, 2, 28), date(2029, 2, 28))),
        (date(2032, 2, 29), (date(2032, 2, 29), date(2032, 2, 29))),
        (date(2029, 3, 1), None),
        (date(2028, 2, 28), None),
    ],
)
def test_a_yearly_event_on_feb_29_moves_to_feb_28(day, expected):
    assert cal.event_occurrence(day, *LEAP_DAY, repeats=True) == expected


@pytest.mark.parametrize(
    ("start", "end", "label"),
    [
        (date(2026, 7, 14), date(2026, 7, 20), "Jul 14–20"),
        (date(2026, 12, 28), date(2027, 1, 3), "Dec 28–Jan 3"),
        (date(2026, 8, 24), date(2026, 8, 24), "Aug 24"),
        (date(2026, 6, 29), date(2026, 7, 2), "Jun 29–Jul 2"),
    ],
)
def test_span_label(start, end, label):
    assert cal.span_label(start, end) == label


def test_holiday_windows_still_label_the_same_way():
    window = cal.holiday_for(date(2026, 10, 28))
    assert window.label == "Halloween (Oct 25–31)"
    assert cal.holiday_for(date(2027, 1, 1)).label == "New Year (Dec 31–Jan 2)"
```

- [ ] **Step 2: Write the failing model tests**

Create `tests/test_theme_events_model.py`:

```python
"""ThemeEvent and the new Profile fields (M16 stage C)."""

from datetime import date

import pytest
from django.core.exceptions import ValidationError

from hub.profiles.models import Profile
from hub.themes.models import ThemeEvent

pytestmark = pytest.mark.django_db


def make(**overrides):
    values = {
        "name": "Camp Quest week",
        "starts_on": date(2027, 7, 14),
        "ends_on": date(2027, 7, 20),
        "slug": "summer",
        "repeats_yearly": True,
    }
    return ThemeEvent(**{**values, **overrides})


def errors(event) -> dict:
    with pytest.raises(ValidationError) as caught:
        event.full_clean()
    return caught.value.message_dict


def test_a_good_event_is_valid():
    make().full_clean()
    make(starts_on=date(2027, 8, 24), ends_on=date(2027, 8, 24)).full_clean()  # one day


def test_the_last_day_cannot_be_before_the_first():
    assert "ends_on" in errors(make(ends_on=date(2027, 7, 13)))


def test_the_theme_must_exist():
    assert "slug" in errors(make(slug="nope"))
    make(slug="default").full_clean()


def test_the_name_is_limited_and_required():
    assert "name" in errors(make(name="x" * 61))
    assert "name" in errors(make(name=""))
    make(name="x" * 60).full_clean()


def test_a_yearly_event_lasts_at_most_364_days():
    make(ends_on=date(2028, 7, 12)).full_clean()  # 364 days after the start
    assert "ends_on" in errors(make(ends_on=date(2028, 7, 13)))  # 365 days
    # A one-time event may be as long as it likes.
    make(ends_on=date(2028, 7, 20), repeats_yearly=False).full_clean()


def test_repeats_yearly_is_on_by_default():
    assert ThemeEvent().repeats_yearly is True


def test_events_are_ordered_by_start_then_id(db):
    late = make(name="Late", starts_on=date(2027, 9, 1), ends_on=date(2027, 9, 2))
    late.save()
    first = make(name="First", starts_on=date(2027, 1, 1), ends_on=date(2027, 1, 2))
    first.save()
    twin = make(name="Twin", starts_on=date(2027, 1, 1), ends_on=date(2027, 1, 2))
    twin.save()
    assert list(ThemeEvent.objects.all()) == [first, twin, late]


def test_occurrence_and_label():
    event = make()
    assert event.occurrence_on(date(2028, 7, 15)) == (date(2028, 7, 14), date(2028, 7, 20))
    assert event.span_label == "Jul 14–20"
    once = make(repeats_yearly=False)
    assert once.occurrence_on(date(2028, 7, 15)) is None
    assert once.occurrence_on(date(2027, 7, 15)) == (date(2027, 7, 14), date(2027, 7, 20))


def test_profiles_have_no_birthday_by_default(household):
    brian = household["brian"]
    assert brian.birthday is None
    assert brian.show_birthday is False
    brian.birthday = date(2014, 12, 2)
    brian.show_birthday = True
    brian.save()
    brian.refresh_from_db()
    assert (brian.birthday, brian.show_birthday) == (date(2014, 12, 2), True)
    assert Profile.objects.filter(show_birthday=True).count() == 1
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `docker compose run --rm --build web pytest tests/test_themes_birthday_calendar.py tests/test_theme_events_model.py -q`
Expected: FAIL (`AttributeError: module 'hub.themes.calendar' has no attribute 'anniversary'`, `ImportError: cannot import name 'ThemeEvent'`).

- [ ] **Step 4: Add the profile fields**

In `hub/profiles/models.py`, add after the `theme_locked` field (before `user`):

```python
    birthday = models.DateField(
        null=True,
        blank=True,
        help_text="Optional. Only the month and day are used; no age is ever shown.",
    )
    show_birthday = models.BooleanField(
        default=False,
        help_text="Opt-in: greet this person on the family screen on their birthday.",
    )
```

Create `hub/profiles/migrations/0003_profile_birthday.py`:

```python
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("profiles", "0002_profile_theme")]

    operations = [
        migrations.AddField(
            model_name="profile",
            name="birthday",
            field=models.DateField(
                blank=True,
                help_text="Optional. Only the month and day are used; no age is ever shown.",
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="profile",
            name="show_birthday",
            field=models.BooleanField(
                default=False,
                help_text="Opt-in: greet this person on the family screen on their birthday.",
            ),
        ),
    ]
```

- [ ] **Step 5: Add the calendar rules**

In `hub/themes/calendar.py`, replace the `Window` class (the whole class, `label` property included) with a `span_label` function placed above it and a `Window` that uses it:

```python
def span_label(start: date, end: date) -> str:
    """"Jul 14–20", "Dec 28–Jan 3" or, for one day, "Aug 24"."""

    def part(d: date) -> str:
        return f"{d:%b} {d.day}"

    if start == end:
        return part(start)
    if (start.year, start.month) == (end.year, end.month):
        return f"{part(start)}–{end.day}"
    return f"{part(start)}–{part(end)}"


@dataclass(frozen=True)
class Window:
    slug: str
    name: str
    start: date
    end: date

    @property
    def label(self) -> str:
        return f"{self.name} ({span_label(self.start, self.end)})"
```

Append at the end of the file:

```python
def _is_leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def anniversary(year: int, month: int, day: int) -> date:
    """That month and day in `year`. Feb 29 falls on Feb 28 in a non-leap year."""
    if month == 2 and day == 29 and not _is_leap(year):
        return date(year, 2, 28)
    return date(year, month, day)


def has_birthday(day: date, birthday: date) -> bool:
    """Is `day` the person's birthday? Only the month and day of `birthday` matter."""
    return anniversary(day.year, birthday.month, birthday.day) == day


def event_occurrence(day: date, start: date, end: date, repeats: bool) -> tuple[date, date] | None:
    """The occurrence of an event that contains `day`, as (first day, last day), or None.

    A one-time event matches its exact dates. A yearly event matches the same month and day
    window in every year from the one it started in; the window keeps its length, so a
    Dec 28 to Jan 3 event runs over the year end, and one that starts on Feb 29 starts on
    Feb 28 in a non-leap year.
    """
    if not repeats:
        return (start, end) if start <= day <= end else None
    length = end - start
    for year in (day.year - 1, day.year):  # the window may have started last year
        if year < start.year:
            continue
        first = anniversary(year, start.month, start.day)
        last = first + length
        if first <= day <= last:
            return first, last
    return None
```

The `event_occurrence` signature line is exactly 100 characters; if `ruff format --check` disagrees, wrap the parameters one per line with a trailing comma.

- [ ] **Step 6: Add the ThemeEvent model**

In `hub/themes/models.py`, replace the imports at the top with:

```python
from __future__ import annotations

from datetime import date

from django.core.exceptions import ValidationError
from django.db import models

from hub.themes import calendar, registry
```

Append to the end of the file:

```python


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
        return calendar.span_label(self.starts_on, self.ends_on)

    def occurrence_on(self, day: date) -> tuple[date, date] | None:
        return calendar.event_occurrence(day, self.starts_on, self.ends_on, self.repeats_yearly)

    def clean(self) -> None:
        if self.slug and registry.get(self.slug) is None:
            raise ValidationError({"slug": "Pick one of the themes."})
        if self.starts_on and self.ends_on:
            if self.ends_on < self.starts_on:
                raise ValidationError({"ends_on": "The last day can't be before the first day."})
            if self.repeats_yearly and (self.ends_on - self.starts_on).days >= 365:
                raise ValidationError({"ends_on": "A yearly event can last at most 364 days."})
```

Create `hub/themes/migrations/0002_themeevent.py`:

```python
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("themes", "0001_initial")]

    operations = [
        migrations.CreateModel(
            name="ThemeEvent",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("name", models.CharField(max_length=60)),
                ("starts_on", models.DateField()),
                ("ends_on", models.DateField(help_text="Last day it applies.")),
                ("slug", models.CharField(max_length=40)),
                ("repeats_yearly", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={"ordering": ["starts_on", "id"]},
        ),
    ]
```

- [ ] **Step 7: Run the tests to verify they pass**

Run: `docker compose run --rm --build web pytest tests/test_themes_birthday_calendar.py tests/test_theme_events_model.py tests/test_themes_calendar.py tests/test_themes_resolver.py -q`
Expected: PASS (including `test_migrations_are_up_to_date` and the unchanged stage A holiday label tests).

- [ ] **Step 8: Lint and commit**

Run: `docker compose run --rm --build web ruff check hub tests config && docker compose run --rm web ruff format --check hub tests config`
Expected: clean.

```bash
git add hub/profiles hub/themes tests/test_themes_birthday_calendar.py tests/test_theme_events_model.py
git commit -m "M16C: birthday fields, ThemeEvent model and date rules" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 2: The Birthday theme and resolution

**Files:**
- Modify: `hub/themes/registry.py`, `hub/themes/resolver.py`, `tests/test_themes_registry.py`
- Create: `hub/themes/personal.py`
- Test: `tests/test_themes_personal.py`

**Interfaces:**
- Consumes (Task 1): `Profile.birthday/show_birthday`, `ThemeEvent`, `ThemeEvent.occurrence_on`, `calendar.has_birthday`, `calendar.span_label`.
- Produces:
  - `registry.THEMES["birthday"]` (`kind="event"`, motif `🎂🎈🎉`), `Theme.get_kind_label` for `"event"` is `"Special day"`.
  - `personal.first_name(profile) -> str`; `personal.join_names(names: list[str]) -> str` (`"A"`, `"A and B"`, `"A, B and C"`); `personal.birthday_names(today: date) -> list[str]`; `personal.EventMatch(event, theme, start, end)`; `personal.event_today(today: date) -> EventMatch | None`.
  - `resolver.Resolved.greeting: str = ""`. A birthday gives `source="birthday"`, `reason="Birthday: Brian"`, `greeting="Happy birthday Brian"`; an event gives `source="event"`, `reason="Event: Camp Quest week (Jul 14–20)"`.

- [ ] **Step 1: Update the registry tests (they now describe the Birthday theme)**

In `tests/test_themes_registry.py`:

1. Replace the `ALLOWED_MOTIF` line with:

```python
ALLOWED_MOTIF = set("❄☀🍂🌷🎆💝🍀🐰🥚🎃🦇🦃🥧🎄🎁⛄🎂🎈🎉")
```

2. In `test_expected_themes_exist`, add `"birthday",` as the last entry of the expected list (after `"christmas",`).

3. In `test_every_theme_has_a_kind_and_name`, change the kind set to:

```python
        assert theme.kind in {"default", "season", "holiday", "event"}
```

4. Append:

```python
def test_the_birthday_theme_is_for_parents_not_kids_pickers():
    birthday = THEMES["birthday"]
    assert (birthday.kind, birthday.motif) == ("event", "🎂🎈🎉")
    assert birthday.kid_ok is False
    assert birthday.get_kind_label == "Special day"
```

- [ ] **Step 2: Write the failing resolver tests**

Create `tests/test_themes_personal.py`:

```python
"""Birthdays and family events in theme resolution (M16 stage C)."""

from datetime import date

import pytest

from hub.profiles.models import Profile
from hub.themes import personal, registry, resolver
from hub.themes.models import ThemeEvent, ThemeOverride

pytestmark = pytest.mark.usefixtures("household")  # also gives the database

DEC_2 = date(2026, 12, 2)  # winter, no holiday
CHRISTMAS = date(2026, 12, 25)


def born(slug, day, show=True):
    Profile.objects.filter(slug=slug).update(birthday=day, show_birthday=show)


def event(name="Camp Quest week", start=date(2027, 7, 14), end=date(2027, 7, 20), **extra):
    values = {"slug": "halloween", "repeats_yearly": True, **extra}
    return ThemeEvent.objects.create(name=name, starts_on=start, ends_on=end, **values)


# --- Birthdays ---------------------------------------------------------------------------


def test_a_shown_birthday_makes_the_house_birthday_themed():
    born("brian", date(2014, 12, 2))
    result = resolver.active_theme(DEC_2)
    assert result.theme is registry.THEMES["birthday"]
    assert result.source == "birthday"
    assert result.reason == "Birthday: Brian"
    assert result.greeting == "Happy birthday Brian"


def test_an_ordinary_day_has_no_greeting():
    born("brian", date(2014, 12, 3))
    result = resolver.active_theme(DEC_2)
    assert (result.theme.slug, result.greeting) == ("winter", "")


def test_a_birthday_beats_a_holiday():
    born("brian", date(2014, 12, 25))
    result = resolver.active_theme(CHRISTMAS)
    assert (result.theme.slug, result.source) == ("birthday", "birthday")


def test_the_manual_override_beats_a_birthday():
    born("brian", date(2014, 12, 2))
    ThemeOverride.set("easter", None, by="Scott")
    result = resolver.active_theme(DEC_2)
    assert (result.theme.slug, result.source, result.greeting) == ("easter", "override", "")


def test_a_persons_own_theme_beats_the_household_birthday():
    born("brian", date(2014, 12, 2))
    brian = Profile.objects.get(slug="brian")
    brian.theme = "autumn"
    brian.save()
    own = resolver.active_theme(DEC_2, profile=brian)
    assert (own.theme.slug, own.source) == ("autumn", "person")
    aiden = Profile.objects.get(slug="aiden")  # no theme of their own: sees the house
    house = resolver.active_theme(DEC_2, profile=aiden)
    assert (house.theme.slug, house.source) == ("birthday", "birthday")


def test_only_opted_in_active_profiles_with_a_date_count():
    born("brian", date(2014, 12, 2), show=False)  # not opted in
    born("aiden", None, show=True)  # no date
    born("tempe", date(2014, 12, 2), show=True)
    Profile.objects.filter(slug="tempe").update(is_active=False)
    assert personal.birthday_names(DEC_2) == []
    assert resolver.active_theme(DEC_2).theme.slug == "winter"


def test_two_birthdays_on_one_day_name_both():
    born("aiden", date(2012, 12, 2))
    born("brian", date(2014, 12, 2))
    result = resolver.active_theme(DEC_2)
    assert result.reason == "Birthday: Aiden and Brian"
    assert result.greeting == "Happy birthday Aiden and Brian"


def test_three_birthdays_read_naturally():
    for slug in ("aiden", "brian", "tempe"):
        born(slug, date(2012, 12, 2))
    assert resolver.active_theme(DEC_2).greeting == "Happy birthday Aiden, Brian and Tempe"


def test_the_greeting_uses_first_names_only_and_never_an_age():
    Profile.objects.filter(slug="brian").update(display_name="Brian Grant")
    born("brian", date(2014, 12, 2))
    result = resolver.active_theme(DEC_2)
    assert result.greeting == "Happy birthday Brian"
    assert "Grant" not in result.reason and "2014" not in result.reason + result.greeting


def test_a_leap_day_birthday_is_celebrated_on_feb_28_in_other_years():
    born("mat", date(2016, 2, 29))
    assert resolver.active_theme(date(2027, 2, 28)).greeting == "Happy birthday Mat"
    assert resolver.active_theme(date(2027, 3, 1)).greeting == ""
    assert resolver.active_theme(date(2028, 2, 29)).greeting == "Happy birthday Mat"


@pytest.mark.parametrize(
    ("names", "expected"),
    [
        (["Brian"], "Brian"),
        (["Aiden", "Brian"], "Aiden and Brian"),
        (["Aiden", "Brian", "Tempe"], "Aiden, Brian and Tempe"),
    ],
)
def test_join_names(names, expected):
    assert personal.join_names(names) == expected


# --- Events ------------------------------------------------------------------------------


def test_an_event_gives_its_theme_and_a_readable_reason():
    event()
    result = resolver.active_theme(date(2027, 7, 15))
    assert result.theme.slug == "halloween"
    assert result.source == "event"
    assert result.reason == "Event: Camp Quest week (Jul 14–20)"
    assert result.greeting == ""


def test_a_yearly_event_comes_back_every_year():
    event()
    assert resolver.active_theme(date(2030, 7, 20)).source == "event"
    assert resolver.active_theme(date(2030, 7, 21)).source == "season"
    assert resolver.active_theme(date(2026, 7, 15)).source == "season"  # before it started


def test_a_one_time_event_matches_only_its_dates():
    event(repeats_yearly=False)
    assert resolver.active_theme(date(2027, 7, 15)).source == "event"
    assert resolver.active_theme(date(2028, 7, 15)).source == "season"


def test_a_yearly_event_across_the_year_end_beats_the_new_year_holiday():
    event("Winter break", date(2026, 12, 28), date(2027, 1, 3), slug="spring")
    jan_2 = resolver.active_theme(date(2028, 1, 2))  # inside the New Year window too
    assert (jan_2.theme.slug, jan_2.source) == ("spring", "event")
    assert jan_2.reason == "Event: Winter break (Dec 28–Jan 3)"


def test_a_leap_day_event_works_in_a_non_leap_year():
    event("Leap day party", date(2028, 2, 29), date(2028, 2, 29), slug="spring")
    result = resolver.active_theme(date(2029, 2, 28))
    assert result.reason == "Event: Leap day party (Feb 28)"


def test_an_event_beats_a_holiday_and_a_birthday_beats_an_event():
    event("Recital", date(2026, 12, 20), date(2026, 12, 22), slug="easter")
    assert resolver.active_theme(date(2026, 12, 21)).theme.slug == "easter"  # not Christmas
    born("brian", date(2014, 12, 21))
    assert resolver.active_theme(date(2026, 12, 21)).theme.slug == "birthday"


def test_the_override_beats_an_event():
    event()
    ThemeOverride.set("winter", None, by="Scott")
    assert resolver.active_theme(date(2027, 7, 15)).source == "override"


def test_the_earliest_start_wins_a_tie():
    event("Long trip", date(2027, 7, 14), date(2027, 7, 20), slug="autumn")
    event("Short party", date(2027, 7, 15), date(2027, 7, 16), slug="spring")
    assert resolver.active_theme(date(2027, 7, 16)).theme.slug == "autumn"
    assert resolver.active_theme(date(2027, 7, 20)).theme.slug == "autumn"


def test_the_earliest_start_is_the_start_in_that_year_for_yearly_events():
    # Both events started in 2026, but in January 2028 the winter-break window began on
    # Dec 28, 2027 and the new-term window on Jan 1, 2028.
    event("Winter break", date(2026, 12, 28), date(2027, 1, 3), slug="spring")
    event("New term", date(2026, 1, 1), date(2026, 1, 5), slug="autumn")
    assert resolver.active_theme(date(2028, 1, 3)).theme.slug == "spring"  # started Dec 28
    assert resolver.active_theme(date(2028, 1, 4)).theme.slug == "autumn"  # the break is over


def test_equal_starts_go_to_the_older_event():
    first = event("First", date(2027, 7, 14), date(2027, 7, 20), slug="autumn")
    event("Second", date(2027, 7, 14), date(2027, 7, 18), slug="spring")
    match = personal.event_today(date(2027, 7, 15))
    assert match.event == first
    assert (match.start, match.end) == (date(2027, 7, 14), date(2027, 7, 20))


def test_an_event_with_an_unknown_theme_is_skipped():
    ThemeEvent.objects.create(
        name="Gone",
        starts_on=date(2027, 7, 14),
        ends_on=date(2027, 7, 20),
        slug="removed-theme",
    )
    event("Real", date(2027, 7, 15), date(2027, 7, 16), slug="autumn")
    assert resolver.active_theme(date(2027, 7, 14)).source == "season"
    assert resolver.active_theme(date(2027, 7, 15)).theme.slug == "autumn"


def test_a_database_error_still_falls_back_to_default(monkeypatch):
    def boom(today):
        raise RuntimeError("database is on fire")

    monkeypatch.setattr(personal, "birthday_names", boom)
    assert resolver.active_theme(DEC_2).theme is registry.DEFAULT


def test_kids_never_see_the_birthday_theme_in_their_picker():
    kid = Profile.objects.get(slug="brian")
    parent = Profile.objects.get(slug="kathleen")
    assert "birthday" not in [t.slug for t in registry.choices_for(kid)]
    assert "birthday" in [t.slug for t in registry.choices_for(parent)]
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `docker compose run --rm --build web pytest tests/test_themes_personal.py tests/test_themes_registry.py -q`
Expected: FAIL (`ImportError: cannot import name 'personal'`, missing `birthday` theme).

- [ ] **Step 4: Add the Birthday theme**

In `hub/themes/registry.py`:

1. Update the `kind` comment in the `Theme` dataclass:

```python
    kind: str  # "default" | "season" | "holiday" | "event"
```

2. Replace `get_kind_label` with:

```python
    @property
    def get_kind_label(self) -> str:
        return {
            "default": "Today's look",
            "season": "Season",
            "holiday": "Holiday",
            "event": "Special day",
        }[self.kind]
```

3. In `_build`, add after the `christmas` entry (inside the list):

```python
        Theme(
            "birthday",
            "Birthday",
            "event",
            "🎂🎈🎉",
            "#170b2b",
            "#25133f",
            "#5b2f8f",
            "#ff9ad5",
            "#c6b4e0",
        ),
```

(Checked with the project's own `hub.themes.colors`: main text 10.4:1 or better on every derived surface, muted 8.9:1 or better, accent 8.7:1 or better, ink on accent 9.8:1. The registry readability tests re-check it.)

- [ ] **Step 5: Add the personal module**

Create `hub/themes/personal.py`:

```python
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
    """"Brian", "Aiden and Brian", "Aiden, Brian and Tempe"."""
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
```

- [ ] **Step 6: Teach the resolver**

In `hub/themes/resolver.py`:

1. Change the import line `from hub.themes import calendar, registry` to:

```python
from hub.themes import calendar, personal, registry
```

2. Update the module docstring first line to: `"""Pick the theme to show (M16): manual override, birthday, event, holiday, then season."""`

3. Replace the `Resolved` dataclass with:

```python
@dataclass(frozen=True)
class Resolved:
    theme: Theme
    reason: str
    source: str  # "override" | "birthday" | "event" | "holiday" | "season" | "person" | ...
    preview_seconds: int = 0
    greeting: str = ""  # "Happy birthday Brian" on a shown birthday, else ""
```

4. In `_resolve`, insert between the override block and `window = calendar.holiday_for(today)`:

```python
    names = personal.birthday_names(today)
    if names:
        who = personal.join_names(names)
        return Resolved(
            registry.THEMES["birthday"],
            f"Birthday: {who}",
            "birthday",
            greeting=f"Happy birthday {who}",
        )
    match = personal.event_today(today)
    if match is not None:
        span = calendar.span_label(match.start, match.end)
        return Resolved(match.theme, f"Event: {match.event.name} ({span})", "event")
```

- [ ] **Step 7: Run the tests to verify they pass**

Run: `docker compose run --rm --build web pytest tests/test_themes_personal.py tests/test_themes_registry.py tests/test_themes_resolver.py tests/test_person_themes.py tests/test_themes_admin.py -q`
Expected: PASS.

- [ ] **Step 8: Lint and commit**

Run: `docker compose run --rm --build web ruff check hub tests config && docker compose run --rm web ruff format --check hub tests config`
Expected: clean.

```bash
git add hub/themes tests/test_themes_registry.py tests/test_themes_personal.py
git commit -m "M16C: Birthday theme, birthday and event resolution" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 3: The greeting on the family view

**Files:**
- Modify: `hub/themes/views.py`, `templates/base.html`, `hub/kiosk/templates/kiosk/_panel_home.html`, `static/js/theme.js`, `static/css/kiosk.css`
- Test: `tests/test_themes_birthday_render.py`

**Interfaces:**
- Consumes (Task 2): `Resolved.greeting`, the `birthday` theme, `personal.*`.
- Produces: `<p class="theme-greeting">` on the family view (Home panel); `data-theme-greeting` on `<body>` of every kiosk page when there is a greeting; `/kiosk/theme` returns `{"theme": slug}` plus `"greeting"` only when there is one; `theme.js` reloads when the slug or the greeting differs.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_themes_birthday_render.py`:

```python
"""The birthday on the screen: greeting, attributes, endpoint, wiring (M16 stage C)."""

from datetime import date
from pathlib import Path

import pytest

from hub.profiles.models import Profile
from hub.themes.models import ThemeOverride

pytestmark = pytest.mark.usefixtures("household", "frozen_now")  # Wed 2026-12-02: winter

CSS = Path("static/css/kiosk.css").read_text()
JS = Path("static/js/theme.js").read_text()


def born(slug, day=date(2014, 12, 2), show=True):
    Profile.objects.filter(slug=slug).update(birthday=day, show_birthday=show)


def enter_pin(client, slug, pin="1234"):
    return client.post(f"/kiosk/pin/{slug}", {"pin": pin})


def test_the_family_view_greets_the_birthday_person(client):
    born("brian")
    html = client.get("/").content.decode()
    assert 'data-theme="birthday"' in html
    assert "--bg:#170b2b" in html
    assert 'class="theme-greeting"' in html
    assert "Happy birthday Brian" in html
    assert 'data-theme-greeting="Happy birthday Brian"' in html
    assert "🎂🎈🎉" in html  # the motif next to the household name


def test_two_birthdays_name_both(client):
    born("aiden")
    born("brian")
    html = client.get("/").content.decode()
    assert "Happy birthday Aiden and Brian" in html


def test_no_greeting_on_an_ordinary_day(client):
    born("brian", date(2014, 12, 3))
    html = client.get("/").content.decode()
    assert 'class="theme-greeting"' not in html
    assert "data-theme-greeting" not in html
    assert 'data-theme="winter"' in html


def test_nobody_opted_out_is_greeted(client):
    born("brian", show=False)
    html = client.get("/").content.decode()
    assert "Happy birthday" not in html and 'data-theme="winter"' in html


def test_no_age_or_birth_year_reaches_the_screen(client):
    born("brian", date(2014, 12, 2))
    for path in ("/", "/week", "/kiosk/theme"):
        text = client.get(path).content.decode()
        assert "2014" not in text, path
        assert "years old" not in text.lower(), path


def test_names_are_escaped(client):
    Profile.objects.filter(slug="brian").update(display_name="Bri<b>an")
    born("brian")
    html = client.get("/").content.decode()
    assert "Happy birthday Bri&lt;b&gt;an" in html
    assert "Bri<b>an" not in html


def test_a_manual_override_hides_the_greeting(client):
    born("brian")
    ThemeOverride.set("easter", None, by="Scott")
    html = client.get("/").content.decode()
    assert 'data-theme="easter"' in html
    assert "Happy birthday" not in html


def test_a_persons_own_view_keeps_their_theme_and_has_no_greeting_block(client):
    born("brian")
    Profile.objects.filter(slug="brian").update(theme="autumn")
    enter_pin(client, "brian")
    html = client.get("/me").content.decode()
    assert 'data-theme="autumn"' in html
    assert 'class="theme-greeting"' not in html


def test_another_persons_view_gets_the_birthday_look_without_the_greeting_block(client):
    born("brian")
    enter_pin(client, "aiden")
    html = client.get("/me").content.decode()
    assert 'data-theme="birthday"' in html
    assert 'class="theme-greeting"' not in html


def test_theme_endpoint_reports_the_greeting(client):
    born("brian")
    response = client.get("/kiosk/theme")
    assert response.json() == {"theme": "birthday", "greeting": "Happy birthday Brian"}


def test_theme_endpoint_stays_small_without_a_greeting(client):
    assert client.get("/kiosk/theme").json() == {"theme": "winter"}


def test_the_script_reloads_when_the_greeting_changes():
    assert "themeGreeting" in JS and "data.greeting" in JS


def test_the_greeting_has_styles_in_the_theme_section():
    section = CSS.split("Themes (milestone 16)", 1)[1]
    assert ".theme-greeting" in section
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `docker compose run --rm --build web pytest tests/test_themes_birthday_render.py -q`
Expected: FAIL (no greeting rendered, no `greeting` key).

- [ ] **Step 3: The endpoint**

In `hub/themes/views.py`, replace the body of `theme_state` with:

```python
    resolved = resolver.for_request(request)
    data = {"theme": resolved.theme.slug}
    if resolved.greeting:
        data["greeting"] = resolved.greeting
    return JsonResponse(data)
```

- [ ] **Step 4: The templates**

In `templates/base.html`, change the `data-theme` line so the greeting is carried too. Replace:

```html
      data-theme="{{ theme_info.theme.slug }}" data-theme-url="{% url 'kiosk:theme' %}"{% if theme_info.preview_seconds %}
```

with:

```html
      data-theme="{{ theme_info.theme.slug }}" data-theme-url="{% url 'kiosk:theme' %}"{% if theme_info.greeting %} data-theme-greeting="{{ theme_info.greeting }}"{% endif %}{% if theme_info.preview_seconds %}
```

(the rest of that line, ` data-theme-preview-seconds="..."{% endif %}`, stays exactly as it is).

In `hub/kiosk/templates/kiosk/_panel_home.html`, add the greeting between the `<h1>` and the `<nav>`. Replace:

```html
    <h1 class="household">{{ household_name }}{% if theme_info.theme.motif %}<span class="theme-motif" aria-hidden="true">{{ theme_info.theme.motif }}</span>{% endif %}</h1>
    <nav class="topbar-nav">
```

with:

```html
    <h1 class="household">{{ household_name }}{% if theme_info.theme.motif %}<span class="theme-motif" aria-hidden="true">{{ theme_info.theme.motif }}</span>{% endif %}</h1>
    {% if theme_info.greeting %}<p class="theme-greeting" role="status">{{ theme_info.greeting }}</p>{% endif %}
    <nav class="topbar-nav">
```

- [ ] **Step 5: The script and the styles**

In `static/js/theme.js`:

1. After the line `const shown = body.dataset.theme;` add:

```js
  const shownGreeting = body.dataset.themeGreeting || "";
```

2. Replace the line `if (data.theme && shown && data.theme !== shown) window.location.reload();` with:

```js
      // A new theme, or a new birthday greeting on the same theme (one birthday after another).
      const greeting = data.greeting || "";
      if (data.theme && shown && (data.theme !== shown || greeting !== shownGreeting)) {
        window.location.reload();
      }
```

3. Update the header comment line `// - Every 10 minutes, ask the server which theme should be showing; reload if it changed` to end with `(or its birthday greeting changed)`.

In `static/css/kiosk.css`, append at the end of the file (inside the existing themes section, after `.theme-form .field-label`):

```css
.theme-greeting {
  flex: 1;
  margin: 0 32px;
  font-size: 48px;
  font-weight: 700;
  text-align: center;
  color: var(--accent);
}
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `docker compose run --rm --build web pytest tests/test_themes_birthday_render.py tests/test_themes_render.py tests/test_pager.py tests/test_kiosk_views.py -q`
Expected: PASS.

- [ ] **Step 7: Lint and commit**

Run: `docker compose run --rm --build web ruff check hub tests config && docker compose run --rm web ruff format --check hub tests config`
Expected: clean.

```bash
git add hub/themes/views.py templates/base.html hub/kiosk/templates static tests/test_themes_birthday_render.py
git commit -m "M16C: birthday greeting on the family view" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

Hand check for the PR (not pytest-able): at 1920x1080 set a profile's birthday to today with the greeting on and look at the Home page; check the greeting is readable at 6 feet and does not crowd the clock, and that night mode still dims over the Birthday theme.

---

### Task 4: Parent tools: birthdays on People, Events on Themes

**Files:**
- Modify: `hub/parents/forms.py`, `hub/parents/views.py`, `hub/parents/urls.py`, `hub/parents/templates/parents/people.html`, `hub/parents/templates/parents/themes.html`
- Create: `hub/parents/templates/parents/birthday_form.html`
- Test: `tests/test_parent_birthdays.py`, `tests/test_parent_theme_events.py`

**Interfaces:**
- Consumes (Tasks 1 and 2): `Profile.birthday/show_birthday`, `ThemeEvent` (with `clean()`, `span_label`), `resolver.active_theme`, `audit_source`, `parent_required`.
- Produces:
  - URL `parents:set_birthday` (`/parent/people/<slug>/birthday`, GET and POST), `parents:theme_event_add` (`/parent/themes/events/add`, POST), `parents:theme_event_delete` (`/parent/themes/events/<int:event_id>/delete`, POST).
  - `BirthdayForm` (`birthday`, `show_birthday`), `ThemeEventForm` (`name`, `starts_on`, `ends_on`, `slug`, `repeats_yearly`) in `hub/parents/forms.py`.
  - Audit actions `profile.birthday`, `theme.event_add`, `theme.event_delete`.

- [ ] **Step 1: Write the failing birthday tests**

Create `tests/test_parent_birthdays.py`:

```python
"""Parents set birthdays on the People page (M16 stage C)."""

from datetime import date

import pytest

from hub.audit.models import AuditLog
from hub.profiles.models import Profile

pytestmark = pytest.mark.usefixtures("household", "frozen_now")  # Wed 2026-12-02


def person(slug):
    return Profile.objects.get(slug=slug)


def enter_pin(client, slug, pin="1234"):
    return client.post(f"/kiosk/pin/{slug}", {"pin": pin})


def actions(name):
    return list(AuditLog.objects.filter(action=name))


def save(client, slug, birthday, show):
    data = {"birthday": birthday}
    if show:
        data["show_birthday"] = "on"
    return client.post(f"/parent/people/{slug}/birthday", data)


# --- Access ------------------------------------------------------------------------------


def test_the_page_needs_a_parent(client):
    assert client.get("/parent/people/brian/birthday")["Location"].startswith("/account/login")
    enter_pin(client, "aiden")
    assert client.get("/parent/people/brian/birthday").status_code == 403
    r = save(client, "brian", "2014-12-02", True)
    assert r.status_code == 403
    assert person("brian").birthday is None and not actions("profile.birthday")


def test_unknown_person_is_a_404(client):
    enter_pin(client, "scott")
    assert client.get("/parent/people/nobody/birthday").status_code == 404


# --- The People page ---------------------------------------------------------------------


def test_people_page_links_to_everyones_birthday_and_shows_who_is_greeted(client):
    Profile.objects.filter(slug="brian").update(birthday=date(2014, 6, 3), show_birthday=True)
    enter_pin(client, "kathleen")
    html = client.get("/parent/people").content.decode()
    for slug in ("scott", "kathleen", "aiden", "brian", "tempe", "elias", "mat"):
        assert f"/parent/people/{slug}/birthday" in html, slug
    assert html.count("birthday greeting on") == 1
    assert "2014-06-03" not in html and "Jun 3" not in html  # the date itself is not listed


# --- Setting -----------------------------------------------------------------------------


def test_set_a_birthday_and_opt_in(client):
    enter_pin(client, "kathleen")
    r = save(client, "brian", "2014-12-02", True)
    assert r.status_code == 302 and r["Location"] == "/parent/people"
    brian = person("brian")
    assert (brian.birthday, brian.show_birthday) == (date(2014, 12, 2), True)
    (entry,) = actions("profile.birthday")
    assert entry.actor.slug == "kathleen" and "Brian" in entry.summary
    assert entry.target_id == str(brian.pk)
    assert entry.metadata == {"show": True, "has_birthday": True}
    assert "2014" not in entry.summary and "2014" not in str(entry.metadata)  # no date in the log


def test_a_birthday_can_be_stored_without_showing_it(client):
    enter_pin(client, "scott")
    save(client, "brian", "2014-12-02", False)
    brian = person("brian")
    assert (brian.birthday, brian.show_birthday) == (date(2014, 12, 2), False)
    (entry,) = actions("profile.birthday")
    assert entry.metadata == {"show": False, "has_birthday": True}


def test_clearing_a_birthday(client):
    Profile.objects.filter(slug="brian").update(birthday=date(2014, 12, 2), show_birthday=True)
    enter_pin(client, "scott")
    save(client, "brian", "", False)
    brian = person("brian")
    assert (brian.birthday, brian.show_birthday) == (None, False)
    (entry,) = actions("profile.birthday")
    assert "Cleared" in entry.summary


def test_parents_can_have_birthdays_too(client):
    enter_pin(client, "scott")
    save(client, "kathleen", "1980-03-04", True)
    assert person("kathleen").show_birthday is True


def test_saving_the_same_values_is_not_logged_again(client):
    enter_pin(client, "scott")
    save(client, "brian", "2014-12-02", True)
    save(client, "brian", "2014-12-02", True)
    assert len(actions("profile.birthday")) == 1


@pytest.mark.parametrize(
    ("birthday", "show"),
    [
        ("", True),  # greeting on, no date
        ("2026-12-03", False),  # tomorrow
        ("not a date", False),
    ],
)
def test_bad_input_changes_nothing(client, birthday, show):
    enter_pin(client, "scott")
    r = save(client, "brian", birthday, show)
    assert r.status_code == 200  # the form again, with the error
    brian = person("brian")
    assert (brian.birthday, brian.show_birthday) == (None, False)
    assert not actions("profile.birthday")


def test_the_form_shows_the_current_values(client):
    Profile.objects.filter(slug="brian").update(birthday=date(2014, 12, 2), show_birthday=True)
    enter_pin(client, "scott")
    html = client.get("/parent/people/brian/birthday").content.decode()
    assert 'value="2014-12-02"' in html
    assert "checked" in html
    assert "No age is ever shown" in html


def test_a_rejected_form_keeps_what_was_typed(client):
    enter_pin(client, "scott")
    html = save(client, "brian", "2026-12-03", True).content.decode()
    assert 'value="2026-12-03"' in html
    assert "That date is in the future." in html


def test_only_the_month_and_day_matter_on_the_screens(client):
    enter_pin(client, "scott")
    save(client, "brian", "2014-12-02", True)
    html = client.get("/").content.decode()  # the shared screen is always the family view
    assert "Happy birthday Brian" in html and "2014" not in html
```

- [ ] **Step 2: Write the failing event tests**

Create `tests/test_parent_theme_events.py`:

```python
"""The Events section on the parent Themes page (M16 stage C)."""

from datetime import date

import pytest

from hub.audit.models import AuditLog
from hub.themes.models import ThemeEvent

pytestmark = pytest.mark.usefixtures("household", "frozen_now")  # Wed 2026-12-02

GOOD = {
    "name": "Camp Quest week",
    "starts_on": "2027-07-14",
    "ends_on": "2027-07-20",
    "slug": "summer",
    "repeats_yearly": "on",
}


def enter_pin(client, slug, pin="1234"):
    return client.post(f"/kiosk/pin/{slug}", {"pin": pin})


def actions(name):
    return list(AuditLog.objects.filter(action=name))


def add(client, **changes):
    data = {**GOOD, **changes}
    posted = {key: value for key, value in data.items() if value is not None}
    return client.post("/parent/themes/events/add", posted)


def make(**changes):
    values = {
        "name": "Camp Quest week",
        "starts_on": date(2027, 7, 14),
        "ends_on": date(2027, 7, 20),
        "slug": "summer",
    }
    return ThemeEvent.objects.create(**{**values, **changes})


# --- Access ------------------------------------------------------------------------------


def test_kids_and_visitors_cannot_manage_events(client):
    assert add(client)["Location"].startswith("/account/login")
    enter_pin(client, "brian")
    assert add(client).status_code == 403
    event = make()
    assert client.post(f"/parent/themes/events/{event.pk}/delete").status_code == 403
    assert ThemeEvent.objects.count() == 1
    assert not actions("theme.event_add") and not actions("theme.event_delete")


def test_only_posts_are_accepted(client):
    enter_pin(client, "scott")
    event = make()
    assert client.get("/parent/themes/events/add").status_code == 405
    assert client.get(f"/parent/themes/events/{event.pk}/delete").status_code == 405


# --- The page ----------------------------------------------------------------------------


def test_the_events_section_starts_empty_and_has_a_form(client):
    enter_pin(client, "scott")
    html = client.get("/parent/themes").content.decode()
    assert "Events" in html and "No events yet" in html
    assert 'action="/parent/themes/events/add"' in html
    assert 'name="repeats_yearly" checked' in html  # on by default


def test_events_are_listed_with_dates_theme_and_repeat(client):
    make()
    make(
        name="Spring break",
        starts_on=date(2027, 3, 20),
        ends_on=date(2027, 3, 28),
        slug="spring",
    )
    make(
        name="Move day",
        starts_on=date(2027, 8, 24),
        ends_on=date(2027, 8, 24),
        repeats_yearly=False,
    )
    enter_pin(client, "scott")
    html = client.get("/parent/themes").content.decode()
    assert "Camp Quest week" in html and "Jul 14–20" in html and "every year" in html
    assert "Spring break" in html and "Mar 20–28" in html
    assert "Move day" in html and "Aug 24" in html
    assert html.index("Spring break") < html.index("Camp Quest week") < html.index("Move day")
    assert html.count("/delete") == 3


# --- Adding ------------------------------------------------------------------------------


def test_add_an_event(client):
    enter_pin(client, "kathleen")
    r = add(client)
    assert r.status_code == 302 and r["Location"] == "/parent/themes"
    event = ThemeEvent.objects.get()
    assert (event.name, event.slug, event.repeats_yearly) == ("Camp Quest week", "summer", True)
    assert (event.starts_on, event.ends_on) == (date(2027, 7, 14), date(2027, 7, 20))
    (entry,) = actions("theme.event_add")
    assert entry.actor.slug == "kathleen"
    assert "Camp Quest week" in entry.summary and "Jul 14–20" in entry.summary
    assert entry.target_id == str(event.pk)
    assert entry.metadata == {
        "slug": "summer",
        "starts_on": "2027-07-14",
        "ends_on": "2027-07-20",
        "repeats_yearly": True,
    }


def test_an_unchecked_repeat_box_means_one_time(client):
    enter_pin(client, "scott")
    add(client, repeats_yearly=None)
    assert ThemeEvent.objects.get().repeats_yearly is False


def test_the_name_is_trimmed(client):
    enter_pin(client, "scott")
    add(client, name="  First day of school  ")
    assert ThemeEvent.objects.get().name == "First day of school"


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"name": ""}, "This field is required."),
        ({"name": "x" * 61}, "at most 60 characters"),
        ({"ends_on": "2027-07-13"}, "The last day can&#x27;t be before the first day."),
        ({"slug": "nope"}, "Select a valid choice."),
        ({"slug": None}, "This field is required."),
        ({"starts_on": "soon"}, "Enter a valid date."),
        ({"ends_on": "2028-07-20"}, "A yearly event can last at most 364 days."),
    ],
)
def test_bad_events_are_refused_and_explained(client, changes, message):
    enter_pin(client, "scott")
    r = add(client, **changes)
    assert r.status_code == 200
    assert message in r.content.decode()
    assert not ThemeEvent.objects.exists() and not actions("theme.event_add")


def test_a_long_one_time_event_is_fine(client):
    enter_pin(client, "scott")
    add(client, ends_on="2028-07-20", repeats_yearly=None)
    assert ThemeEvent.objects.count() == 1


def test_a_refused_form_keeps_what_was_typed(client):
    enter_pin(client, "scott")
    html = add(client, name="Camp", ends_on="2027-07-13").content.decode()
    assert 'value="Camp"' in html and 'value="2027-07-14"' in html


# --- Deleting ----------------------------------------------------------------------------


def test_delete_an_event(client):
    event = make()
    enter_pin(client, "scott")
    r = client.post(f"/parent/themes/events/{event.pk}/delete")
    assert r.status_code == 302 and r["Location"] == "/parent/themes"
    assert not ThemeEvent.objects.exists()
    (entry,) = actions("theme.event_delete")
    assert entry.actor.slug == "scott" and "Camp Quest week" in entry.summary
    assert entry.target_id == str(event.pk)


def test_deleting_a_missing_event_is_a_404(client):
    enter_pin(client, "scott")
    assert client.post("/parent/themes/events/999/delete").status_code == 404
    assert not actions("theme.event_delete")


# --- Effect ------------------------------------------------------------------------------


def test_an_event_today_shows_on_the_screen_and_the_themes_page(client):
    enter_pin(client, "scott")
    add(
        client,
        name="First day of school",
        starts_on="2026-12-02",
        ends_on="2026-12-02",
        slug="easter",
    )
    html = client.get("/parent/themes").content.decode()
    assert "Event: First day of school (Dec 2)" in html
    assert client.get("/kiosk/theme").json() == {"theme": "easter"}
    assert 'data-theme="easter"' in client.get("/").content.decode()
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `docker compose run --rm --build web pytest tests/test_parent_birthdays.py tests/test_parent_theme_events.py -q`
Expected: FAIL (404s: the URLs do not exist).

- [ ] **Step 4: The forms**

In `hub/parents/forms.py`:

1. Add imports so the import block reads (alphabetical, as ruff's isort wants):

```python
from hub.chores.models import WEEKDAY_NAMES, Chore, weekdays_mask
from hub.core import clock
from hub.profiles.models import Profile
from hub.themes import registry
from hub.themes.models import ThemeEvent
```

2. Append at the end of the file:

```python
class BirthdayForm(forms.Form):
    """A person's birthday and whether the family screen greets them on it."""

    birthday = forms.DateField(required=False)
    show_birthday = forms.BooleanField(required=False)

    def clean_birthday(self):
        value = self.cleaned_data.get("birthday")
        if value and value > clock.local_now().date():
            raise forms.ValidationError("That date is in the future.")
        return value

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("show_birthday") and not cleaned.get("birthday") and not self.errors:
            self.add_error("show_birthday", "Add the date first, or turn this off.")
        return cleaned


class ThemeEventForm(forms.ModelForm):
    """A family event with its own theme. Date and length rules live on the model."""

    slug = forms.ChoiceField(choices=[(slug, t.name) for slug, t in registry.THEMES.items()])

    class Meta:
        model = ThemeEvent
        fields = ["name", "starts_on", "ends_on", "slug", "repeats_yearly"]
```

- [ ] **Step 5: The views and URLs**

In `hub/parents/views.py`:

1. Update the imports: in the `from hub.parents.forms import (...)` list add `BirthdayForm,` (before `ChoreForm,`) and `ThemeEventForm,` (after `ThemeForm,`); change `from hub.themes.models import ThemeOverride` to `from hub.themes.models import ThemeEvent, ThemeOverride`. The `forms` import list order must stay isort-sorted: `ADJUST_CHOICES, ICONS, THEME_DURATIONS, BirthdayForm, ChoreForm, PinForm, PointsForm, ThemeEventForm, ThemeForm` (constants first, then classes, as ruff sorts it).

2. Add this view after `theme_lock` (before the `# --- Points` banner):

```python
@require_http_methods(["GET", "POST"])
@parent_required
def set_birthday(request, slug: str):
    """Set (or clear) a person's birthday and whether the family screen greets them."""
    target = get_object_or_404(Profile, slug=slug, is_active=True)
    form = BirthdayForm(
        request.POST or None,
        initial={"birthday": target.birthday, "show_birthday": target.show_birthday},
    )
    if request.method == "POST" and form.is_valid():
        birthday = form.cleaned_data["birthday"]
        show = form.cleaned_data["show_birthday"]
        if (birthday, show) != (target.birthday, target.show_birthday):
            target.birthday = birthday
            target.show_birthday = show
            target.save(update_fields=["birthday", "show_birthday", "updated_at"])
            name = target.display_name
            if show:
                summary = f"Set {name}'s birthday and turned the family-screen greeting on"
            elif birthday:
                summary = f"Set {name}'s birthday; no greeting on the family screen"
            else:
                summary = f"Cleared {name}'s birthday"
            audit.record(
                "profile.birthday",
                summary,  # never the date: it is personal and only month and day are used
                source=audit_source(request),
                actor=request.parent,
                target=target,
                metadata={"show": show, "has_birthday": birthday is not None},
                request=request,
            )
        messages.success(request, f"Saved {target.display_name}'s birthday settings")
        return redirect("parents:people")
    if form.is_bound:
        birthday_text = form.data.get("birthday", "")
        show_checked = "show_birthday" in form.data
    else:
        birthday_text = target.birthday.isoformat() if target.birthday else ""
        show_checked = target.show_birthday
    return _page(
        request,
        "parents/birthday_form.html",
        "people",
        form=form,
        target=target,
        birthday_text=birthday_text,
        show_checked=show_checked,
    )
```

3. Replace the whole `themes` view (the function with the `"""What the screens are showing..."""` docstring) with a view plus a page helper:

```python
def _themes_page(request, event_form=None):
    today = clock.local_now().date()
    override = ThemeOverride.current()
    events = list(ThemeEvent.objects.all())
    for event in events:
        event.theme = registry.get(event.slug)
    if event_form is None:
        event_form = ThemeEventForm(
            initial={"starts_on": today, "ends_on": today, "repeats_yearly": True}
        )
    return _page(
        request,
        "parents/themes.html",
        "themes",
        resolved=resolver.active_theme(today),
        override=override if override is not None and override.is_active_on(today) else None,
        themes=list(registry.THEMES.values()),
        durations=THEME_DURATIONS,
        events=events,
        event_form=event_form,
    )


@require_http_methods(["GET", "POST"])
@parent_required
def themes(request):
    """What the screens are showing, plus a manual override, a short preview and events."""
    if request.method == "POST":
        return _themes_post(request)
    return _themes_page(request)
```

4. Add after `_themes_post` (before the `# --- Activity` banner):

```python
@require_POST
@parent_required
def theme_event_add(request):
    form = ThemeEventForm(request.POST)
    if not form.is_valid():
        return _themes_page(request, event_form=form)
    with transaction.atomic():
        event = form.save()
        theme = registry.THEMES[event.slug]
        audit.record(
            "theme.event_add",
            f"Added the event {event.name} ({event.span_label}) with the {theme.name} theme",
            source=audit_source(request),
            actor=request.parent,
            target=event,
            metadata={
                "slug": event.slug,
                "starts_on": event.starts_on.isoformat(),
                "ends_on": event.ends_on.isoformat(),
                "repeats_yearly": event.repeats_yearly,
            },
            request=request,
        )
    messages.success(request, f"Added “{event.name}”")
    return redirect("parents:themes")


@require_POST
@parent_required
def theme_event_delete(request, event_id: int):
    event = get_object_or_404(ThemeEvent, pk=event_id)
    with transaction.atomic():
        audit.record(
            "theme.event_delete",
            f"Deleted the event {event.name} ({event.span_label})",
            source=audit_source(request),
            actor=request.parent,
            target=event,
            metadata={"slug": event.slug},
            request=request,
        )
        event.delete()
    messages.success(request, f"Deleted “{event.name}”")
    return redirect("parents:themes")
```

In `hub/parents/urls.py`, add after the `theme-lock` line:

```python
    path("people/<slug:slug>/birthday", views.set_birthday, name="set_birthday"),
```

and after the `themes` line:

```python
    path("themes/events/add", views.theme_event_add, name="theme_event_add"),
    path(
        "themes/events/<int:event_id>/delete",
        views.theme_event_delete,
        name="theme_event_delete",
    ),
```

- [ ] **Step 6: The templates**

Create `hub/parents/templates/parents/birthday_form.html`:

```html
{% extends "parents/base.html" %}
{% block panel %}
<form class="event-form admin-form" method="post" autocomplete="off">
  {% csrf_token %}
  <p class="field-label field-wide">{{ target.avatar }} Birthday for {{ target.display_name }}</p>
  <p class="panel-note field-wide">Only the month and day are used, and only for the greeting on the family screen. No age is ever shown. The greeting uses first names and appears only when it is turned on here.</p>
  <div class="field">
    <label for="id_birthday">Birthday</label>
    <input type="date" name="birthday" id="id_birthday" value="{{ birthday_text }}">
    {% for e in form.birthday.errors %}<p class="field-error">{{ e }}</p>{% endfor %}
  </div>
  <div class="field">
    <span class="field-label">On the family screen?</span>
    <label class="toggle"><input type="checkbox" name="show_birthday"{% if show_checked %} checked{% endif %}> <span>Greet {{ target.display_name }} on their birthday</span></label>
    {% for e in form.show_birthday.errors %}<p class="field-error">{{ e }}</p>{% endfor %}
  </div>
  <div class="form-actions">
    <a class="nav-button" href="{% url 'parents:people' %}">Cancel</a>
    <button type="submit" class="done-button">Save</button>
  </div>
</form>
{% endblock %}
```

In `hub/parents/templates/parents/people.html`:

1. In the `admin-meta` span, add after the `theme locked` fragment (same line, before `</span>`):

```html
{% if p.show_birthday %} · birthday greeting on{% endif %}
```

2. Add the Birthday button for every row, right after the `{% endif %}` that closes the `{% if p.can_set %}` block and before `{% if p.is_kid %}`:

```html
      <a class="nav-button" href="{% url 'parents:set_birthday' p.slug %}">🎂 Birthday</a>
```

In `hub/parents/templates/parents/themes.html`, append after the closing `</form>` and before `{% endblock %}`:

```html
<h2 class="panel-title events-title">Events</h2>
<p class="panel-note">Give the screens their own look for a few days, like the first day of school or Camp Quest week. Birthdays come first, then events, then holidays. A manual theme above still wins over all of them.</p>
{% if events %}
  <ul class="admin-list compact">
    {% for e in events %}
      <li class="admin-row">
        <span class="admin-main">
          <span class="admin-title">{{ e.name }}</span>
          <span class="admin-meta">{{ e.span_label }}{% if e.repeats_yearly %} · every year{% else %} · {{ e.starts_on|date:"Y" }}{% endif %} · {{ e.theme.name|default:e.slug }} theme</span>
        </span>
        <form method="post" action="{% url 'parents:theme_event_delete' e.pk %}">{% csrf_token %}<button type="submit" class="nav-button">🗑️ Delete</button></form>
      </li>
    {% endfor %}
  </ul>
{% else %}
  <p class="panel-note">No events yet.</p>
{% endif %}
<form method="post" action="{% url 'parents:theme_event_add' %}" class="event-form admin-form">
  {% csrf_token %}
  <p class="field-label field-wide">Add an event</p>
  {% for e in event_form.non_field_errors %}<p class="field-error field-wide">{{ e }}</p>{% endfor %}
  <div class="field field-wide">
    <label for="id_event_name">Name</label>
    <input type="text" name="name" id="id_event_name" maxlength="60" value="{{ event_form.name.value|default_if_none:'' }}" placeholder="First day of school" autocomplete="off">
    {% for e in event_form.name.errors %}<p class="field-error">{{ e }}</p>{% endfor %}
  </div>
  <div class="field">
    <label for="id_event_starts_on">First day</label>
    <input type="date" name="starts_on" id="id_event_starts_on" value="{% if event_form.is_bound %}{{ event_form.data.starts_on }}{% else %}{{ event_form.initial.starts_on|date:'Y-m-d' }}{% endif %}">
    {% for e in event_form.starts_on.errors %}<p class="field-error">{{ e }}</p>{% endfor %}
  </div>
  <div class="field">
    <label for="id_event_ends_on">Last day</label>
    <input type="date" name="ends_on" id="id_event_ends_on" value="{% if event_form.is_bound %}{{ event_form.data.ends_on }}{% else %}{{ event_form.initial.ends_on|date:'Y-m-d' }}{% endif %}">
    {% for e in event_form.ends_on.errors %}<p class="field-error">{{ e }}</p>{% endfor %}
  </div>
  <div class="field field-wide">
    <span class="field-label">Theme</span>
    <div class="chip-row">
      {% for t in themes %}
        <label class="chip radio-chip"><input type="radio" name="slug" value="{{ t.slug }}"{% if t.slug == event_form.slug.value %} checked{% endif %}><span>{{ t.name }}{% if t.motif %} <span aria-hidden="true">{{ t.motif }}</span>{% endif %}</span></label>
      {% endfor %}
    </div>
    {% for e in event_form.slug.errors %}<p class="field-error">{{ e }}</p>{% endfor %}
  </div>
  <div class="field field-wide">
    <label class="toggle"><input type="checkbox" name="repeats_yearly"{% if not event_form.is_bound or event_form.data.repeats_yearly %} checked{% endif %}> <span>Every year</span></label>
  </div>
  <div class="form-actions">
    <button type="submit" class="done-button">Add event</button>
  </div>
</form>
```

Notes for the implementer: the chip radios reuse the stage A `radio-chip` styling (hidden input, highlighted when checked). The theme list is the `themes` list the view already passes. On an unbound form `event_form.slug.value` is `None`, so no chip is pre-checked and the browser sends no `slug`; that is deliberate (a parent must pick), and the form answers "This field is required.". The test `test_the_events_section_starts_empty_and_has_a_form` looks for `name="repeats_yearly" checked`, which matches the markup above.

Add to `static/css/kiosk.css` (end of the themes section):

```css
.events-title { margin-top: 40px; }
```

- [ ] **Step 7: Run the tests to verify they pass**

Run: `docker compose run --rm --build web pytest tests/test_parent_birthdays.py tests/test_parent_theme_events.py tests/test_themes_admin.py tests/test_person_theme_lock.py tests/test_parents.py -q`
Expected: PASS. If `test_names_are_escaped`-style assertions on apostrophes fail, remember Django escapes `'` as `&#x27;` in templates (the event test already expects that).

- [ ] **Step 8: Lint and commit**

Run: `docker compose run --rm --build web ruff check hub tests config && docker compose run --rm web ruff format --check hub tests config`
Expected: clean. Likely format fixes to hand-apply: a test line over 100 characters (wrap the `make(...)` and `add(...)` calls one argument per line with a trailing comma).

```bash
git add hub/parents static/css/kiosk.css tests/test_parent_birthdays.py tests/test_parent_theme_events.py
git commit -m "M16C: parent birthday page and Events section" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 5: Docs and the full run

**Files:**
- Modify: `README.md`, `docs/phase2-plan.md`

**Interfaces:**
- Consumes: everything above. Produces: documentation only.

- [ ] **Step 1: README**

In `README.md`, at the end of the `Themes:` paragraph (the one that ends "...onto the house theme from Parent tools, People."), append:

```
 Birthdays: a parent sets a birthday and turns the greeting on per person under Parent tools, People, then 🎂 Birthday (opt-in, off by default). On that day the family view switches to the Birthday theme and says "Happy birthday" with first names only; no age is ever shown. Family events (first day of school, Camp Quest week) are added under Parent tools, Themes, Events: a name, first and last day, a theme, and "Every year". Order of precedence: manual theme, birthday, event, holiday, season; a person's own theme still wins on their own view.
```

- [ ] **Step 2: Phase 2 plan**

In `docs/phase2-plan.md`, add a row after the `16B` row in the milestone table:

```
| 16C | Birthdays and family events | Birthday theme with a first-name greeting on the family view (opt-in per person), `ThemeEvent` rows managed on the Themes page with yearly repeat, audit log (spec in `docs/superpowers/specs/2026-12-05-themes-design.md`) | date rules (Feb 29, year-spanning), resolution order, privacy, greeting rendering, parent forms |
```

And replace the `**Status:**` line under "Themes for holidays, events and seasons" with:

```
- **Status:** stages A, B and C (household themes, per-person themes with parent lock, birthdays and family events) are built as M16A, M16B and M16C. Spec: `docs/superpowers/specs/2026-12-05-themes-design.md`.
```

- [ ] **Step 3: Full test run and lint**

Run: `docker compose run --rm --build web pytest -q`
Expected: all pass (stage A and B suites unchanged apart from the registry test edits in Task 2).

Run: `docker compose run --rm --build web ruff check hub tests config && docker compose run --rm web ruff format --check hub tests config`
Expected: clean.

- [ ] **Step 4: Commit**

```bash
git add README.md docs/phase2-plan.md
git commit -m "M16C: docs" -m "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

Hand checks to report in the PR (not testable with pytest), at 1920x1080: how the Birthday theme looks on the family view with one and two names; the Events form on the Themes page (touch sizes, date pickers); night mode over the Birthday theme.

---

## Self-review notes

- **Spec coverage (stage C):** `Profile.birthday` and `show_birthday`, parent-set on People, opt-in default off (Tasks 1 and 4); built-in Birthday theme with readable palette and allowlisted motif, `kind="event"` (Task 2); greeting with first names, two names joined, only shown birthdays, nothing about age (Tasks 2 to 4, tests assert no year in HTML, JSON, audit log); order override > birthday > event > holiday > season with personal theme still winning (Task 2, tests for each pair); `ThemeEvent` with validation, Events section, add and delete, audit `theme.event_add`/`theme.event_delete` (Tasks 1 and 4); yearly repeat with Feb 29 and year-spanning ranges, earliest start wins a tie (Tasks 1 and 2); reasons `Birthday: Brian` and `Event: Camp Quest week (Jul 14–20)` (Task 2); no new dependency, outbound call or CSS variables.
- **Beyond the spec but needed:** `/kiosk/theme` and `theme.js` also compare the greeting, because the slug stays `birthday` when one birthday follows another and the family view would otherwise show yesterday's name until the next slug change. The `greeting` key is only added when present, so stage A's endpoint tests are unchanged.
- **Placeholder scan:** no TBDs; every step has full code. Test files are given whole, so create them as written.
- **Names used across tasks:** `Profile.birthday/show_birthday`, `ThemeEvent` (`name`, `starts_on`, `ends_on`, `slug`, `repeats_yearly`, `span_label`, `occurrence_on`), `calendar.span_label/anniversary/has_birthday/event_occurrence`, `personal.first_name/join_names/birthday_names/event_today/EventMatch`, `Resolved.greeting`, sources `birthday` and `event`, theme slug `birthday`, kind `event`, URL names `parents:set_birthday`, `parents:theme_event_add`, `parents:theme_event_delete`, audit actions `profile.birthday`, `theme.event_add`, `theme.event_delete`, template `parents/birthday_form.html`, CSS class `theme-greeting`, body attribute `data-theme-greeting`.
- **Open for the PR description:** Feb 28 for leap-day birthdays; full date in the parent form but only month and day used; Birthday theme visible to parents only; no event edit UI.
