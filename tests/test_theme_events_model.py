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


def test_a_one_time_event_over_a_year_end_names_its_years_but_a_yearly_one_does_not():
    span = {"starts_on": date(2026, 1, 5), "ends_on": date(2027, 1, 3)}
    assert make(repeats_yearly=False, **span).span_label == "Jan 5, 2026–Jan 3, 2027"
    year_end = {"starts_on": date(2026, 12, 28), "ends_on": date(2027, 1, 3)}
    assert make(repeats_yearly=True, **year_end).span_label == "Dec 28–Jan 3"
    assert make(repeats_yearly=False).span_label == "Jul 14–20"


def test_the_yearly_length_error_says_what_to_do():
    message = errors(make(ends_on=date(2028, 7, 13)))["ends_on"][0]
    assert message == "A yearly event must be shorter than a year (at most 364 days)."
