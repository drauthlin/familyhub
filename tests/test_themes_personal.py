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
