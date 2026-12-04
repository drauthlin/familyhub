"""Adding calendar events from the kiosk (written to HA via calendar.create_event).

Rules:
- Only a person whose view is open (after their PIN) can add an event.
- Parents can add to any HA calendar, and can tag a family event for one person.
- Kids can add only to the family calendar; the event is tagged with their
  name ("Soccer [Brian]") so it shows in their color.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from django import forms
from django.conf import settings

from hub.integrations.homeassistant import CalendarInfo, NewEvent
from hub.profiles.models import Profile

DURATIONS = [
    (30, "30 min"),
    (60, "1 hour"),
    (90, "1½ hours"),
    (120, "2 hours"),
    (180, "3 hours"),
    (240, "4 hours"),
]


def _time_choices() -> list[tuple[str, str]]:
    choices = []
    for minutes in range(6 * 60, 23 * 60, 15):  # 6:00 AM to 10:45 PM
        t = time(minutes // 60, minutes % 60)
        hour = t.hour % 12 or 12
        label = f"{hour}:{t.minute:02d} {'AM' if t.hour < 12 else 'PM'}"
        choices.append((t.strftime("%H:%M"), label))
    return choices


TIME_CHOICES = _time_choices()


def allowed_calendars(profile: Profile, calendars: list[CalendarInfo]) -> list[CalendarInfo]:
    if profile.is_kid:
        return [c for c in calendars if c.entity_id == settings.KIOSK_FAMILY_CALENDAR]
    return calendars


class EventForm(forms.Form):
    title = forms.CharField(max_length=100, strip=True)
    calendar = forms.ChoiceField()
    for_person = forms.ChoiceField(required=False)
    day = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    all_day = forms.BooleanField(required=False)
    start = forms.ChoiceField(choices=TIME_CHOICES, required=False, initial="16:00")
    duration = forms.TypedChoiceField(
        choices=DURATIONS, coerce=int, required=False, initial=60, empty_value=60
    )
    location = forms.CharField(max_length=100, required=False, strip=True)

    def __init__(self, *args, profile: Profile, calendars: list[CalendarInfo], today: date, **kw):
        super().__init__(*args, **kw)
        self.profile = profile
        self.today = today
        allowed = allowed_calendars(profile, calendars)
        self.fields["calendar"].choices = [(c.entity_id, c.name) for c in allowed]
        if allowed:
            own = next((c for c in allowed if c.entity_id == profile.calendar_entity), None)
            self.fields["calendar"].initial = (own or allowed[0]).entity_id
        people = Profile.objects.filter(is_active=True)
        self.fields["for_person"].choices = [("", "Everyone")] + [
            (p.slug, p.display_name) for p in people
        ]
        self.fields["day"].initial = today

    def clean_day(self):
        day = self.cleaned_data["day"]
        if not (self.today - timedelta(days=1) <= day <= self.today + timedelta(days=366)):
            raise forms.ValidationError("Pick a date from today up to a year ahead.")
        return day

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("all_day") and not cleaned.get("start"):
            self.add_error("start", "Pick a start time, or make it all day.")
        return cleaned

    def to_event(self, tz) -> tuple[str, NewEvent]:
        """The calendar to write to and the event, with the person tag applied."""
        data = self.cleaned_data
        title = data["title"]
        tagged = None
        if self.profile.is_kid:
            tagged = self.profile
        elif data.get("for_person") and data["calendar"] == settings.KIOSK_FAMILY_CALENDAR:
            tagged = Profile.objects.filter(slug=data["for_person"], is_active=True).first()
        if tagged:
            title = f"{title} [{tagged.display_name}]"

        day = data["day"]
        if data.get("all_day"):
            start, end = day, day + timedelta(days=1)
        else:
            start = datetime.combine(day, time.fromisoformat(data["start"]), tzinfo=tz)
            end = start + timedelta(minutes=data.get("duration") or 60)
        return data["calendar"], NewEvent(
            summary=title, start=start, end=end, location=data.get("location", "")
        )
