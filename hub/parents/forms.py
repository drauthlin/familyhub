"""Touch-friendly forms for the parent tools. Validation lives here."""

from __future__ import annotations

import calendar
from datetime import date, timedelta

from django import forms

from hub.chores.models import WEEKDAY_NAMES, Chore, weekdays_mask
from hub.profiles.models import Profile, birthday_date
from hub.themes import registry
from hub.themes.models import ThemeEvent

ICONS = [
    "🐈",
    "🐕",
    "🍽️",
    "🛏️",
    "🗑️",
    "🧽",
    "🪴",
    "🧺",
    "🧹",
    "📚",
    "🦷",
    "🎒",
    "🚗",
    "🍳",
    "🧸",
    "✅",
]
POINT_CHOICES = [(n, str(n)) for n in (1, 2, 3, 4, 5, 6, 8, 10, 15, 20)]
ADJUST_CHOICES = [(n, f"{n:+d}") for n in (-10, -5, -3, -2, -1, 1, 2, 3, 5, 10)]


class ChoreForm(forms.ModelForm):
    days = forms.TypedMultipleChoiceField(
        choices=list(enumerate(WEEKDAY_NAMES)),
        coerce=int,
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )
    points = forms.TypedChoiceField(choices=POINT_CHOICES, coerce=int)

    class Meta:
        model = Chore
        fields = [
            "title",
            "icon",
            "points",
            "assignees",
            "rotation",
            "recurrence",
            "starts_on",
            "requires_approval",
        ]
        widgets = {
            "assignees": forms.CheckboxSelectMultiple,
            "starts_on": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assignees"].queryset = Profile.objects.filter(is_active=True)
        self.fields["icon"].max_length = 8
        mask = self.instance.weekdays or 0
        self.initial.setdefault("days", [i for i in range(7) if mask & (1 << i)])

    def clean(self):
        cleaned = super().clean()
        self.instance.weekdays = weekdays_mask(cleaned.get("days") or [])
        if cleaned.get("recurrence") == Chore.Recurrence.WEEKLY and not cleaned.get("days"):
            self.add_error("days", "Pick at least one day.")
            self.instance.weekdays = weekdays_mask(range(7))  # error already shown on days
        rotation = cleaned.get("rotation")
        assignees = cleaned.get("assignees")
        if rotation and assignees is not None and len(assignees) < 2:
            self.add_error("rotation", "Taking turns needs at least two people.")
        return cleaned


class PinForm(forms.Form):
    pin = forms.RegexField(regex=r"^\d{4}$", error_messages={"invalid": "Use exactly 4 digits."})
    confirm = forms.CharField()

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("pin") and cleaned.get("pin") != cleaned.get("confirm"):
            self.add_error("confirm", "The two PINs don't match.")
        return cleaned


class PointsForm(forms.Form):
    kid = forms.ModelChoiceField(
        queryset=Profile.objects.filter(is_active=True, role=Profile.Role.KID),
        to_field_name="slug",
    )
    delta = forms.TypedChoiceField(choices=ADJUST_CHOICES, coerce=int)
    note = forms.CharField(max_length=120, strip=True)


THEME_DURATIONS = [
    ("0", "Until I clear it"),
    ("1", "Just today"),
    ("3", "3 days"),
    ("7", "A week"),
    ("14", "2 weeks"),
    ("30", "A month"),
]


class ThemeForm(forms.Form):
    """Choosing a household theme. `duration` is days (0 = until cleared)."""

    theme = forms.ChoiceField(choices=[(slug, t.name) for slug, t in registry.THEMES.items()])
    duration = forms.ChoiceField(choices=THEME_DURATIONS, required=False, initial="0")

    def last_day(self, today: date) -> date | None:
        days = int(self.cleaned_data.get("duration") or 0)
        return today + timedelta(days=days - 1) if days else None


class BirthdayForm(forms.Form):
    """A person's birthday and whether the family screen greets them on it."""

    MONTHS = [(i, calendar.month_name[i]) for i in range(1, 13)]
    DAYS = list(range(1, 32))

    birth_month = forms.TypedChoiceField(
        choices=MONTHS, coerce=int, required=False, empty_value=None
    )
    birth_day = forms.TypedChoiceField(
        choices=[(d, str(d)) for d in DAYS], coerce=int, required=False, empty_value=None
    )
    show_birthday = forms.BooleanField(required=False)
    birthday = None  # set by clean(): the date to store (placeholder year), or None

    def clean(self):
        cleaned = super().clean()
        month, day = cleaned.get("birth_month"), cleaned.get("birth_day")
        self.birthday = None
        if not self.errors and (month or day):
            if not (month and day):
                self.add_error("birth_day", "Choose both a month and a day, or leave both blank.")
            else:
                try:
                    self.birthday = birthday_date(month, day)
                except ValueError:
                    self.add_error("birth_day", f"That month does not have a day {day}.")
        if cleaned.get("show_birthday") and not self.birthday and not self.errors:
            self.add_error("show_birthday", "Add the month and day first, or turn this off.")
        return cleaned


class ThemeEventForm(forms.ModelForm):
    """A family event with its own theme. Date and length rules live on the model."""

    slug = forms.ChoiceField(choices=[(slug, t.name) for slug, t in registry.THEMES.items()])

    class Meta:
        model = ThemeEvent
        fields = ["name", "starts_on", "ends_on", "slug", "repeats_yearly"]
