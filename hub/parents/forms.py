"""Touch-friendly forms for the parent tools. Validation lives here."""

from __future__ import annotations

from django import forms

from hub.chores.models import WEEKDAY_NAMES, Chore, weekdays_mask
from hub.profiles.models import Profile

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
