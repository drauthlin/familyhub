"""Chores (milestone 10): recurrence engine, seed, kid view, mark done."""

from datetime import date, timedelta

import pytest
from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command

from hub.chores.admin import ChoreForm
from hub.chores.models import Chore, ChoreCompletion, weekdays_mask
from hub.chores.schedule import assignees_on, chores_for, occurrence_index, occurs_on

from .conftest import FROZEN_NOW

pytestmark = pytest.mark.usefixtures("household", "frozen_now")

TODAY = FROZEN_NOW.date()  # Wednesday 2026-12-02
MON = date(2026, 11, 30)
HX = {"HTTP_HX_REQUEST": "true"}


def make(household, slugs, **kw):
    kw.setdefault("title", "Chore")
    kw.setdefault("starts_on", MON)
    chore = Chore.objects.create(**kw)
    chore.assignees.set([household[s] for s in slugs])
    return chore


def enter_pin(client, slug, pin="1234"):
    return client.post(f"/kiosk/pin/{slug}", {"pin": pin})


def mark(client, chore, action="done"):
    return client.post(f"/chores/{chore.pk}/mark", {"action": action}, **HX)


# --- Recurrence engine --------------------------------------------------------------


def test_weekdays_mask():
    assert weekdays_mask([0, 3]) == 0b1001
    with pytest.raises(ValueError):
        weekdays_mask([7])


def test_once_daily_weekly(household):
    once = make(household, ["elias"], recurrence="once", starts_on=TODAY)
    daily = make(household, ["elias"], recurrence="daily")
    weekly = make(household, ["elias"], recurrence="weekly", weekdays=weekdays_mask([0, 3]))
    assert occurs_on(once, TODAY) and not occurs_on(once, TODAY + timedelta(days=1))
    assert all(occurs_on(daily, MON + timedelta(days=i)) for i in range(14))
    days = [d for d in range(14) if occurs_on(weekly, MON + timedelta(days=d))]
    assert days == [0, 3, 7, 10]  # Mon and Thu, two weeks


def test_start_end_and_inactive(household):
    chore = make(household, ["elias"], starts_on=TODAY, ends_on=TODAY + timedelta(days=2))
    assert not occurs_on(chore, TODAY - timedelta(days=1))
    assert occurs_on(chore, TODAY + timedelta(days=2))
    assert not occurs_on(chore, TODAY + timedelta(days=3))
    chore.is_active = False
    assert not occurs_on(chore, TODAY)


def test_validation(household):
    with pytest.raises(ValidationError):
        Chore(title="x", recurrence="weekly", weekdays=0, starts_on=TODAY).clean()
    with pytest.raises(ValidationError):
        Chore(title="x", starts_on=TODAY, ends_on=TODAY - timedelta(days=1)).clean()


def test_daily_rotation_alternates(household):
    chore = make(household, ["aiden", "brian"], rotation=True)
    who = [assignees_on(chore, MON + timedelta(days=i))[0].slug for i in range(4)]
    assert who == ["aiden", "brian", "aiden", "brian"]


def test_weekly_rotation_counts_occurrences_not_days(household):
    # Mon/Thu chore rotating between three kids: turns follow occurrences across weeks.
    chore = make(
        household,
        ["tempe", "elias", "mat"],
        rotation=True,
        recurrence="weekly",
        weekdays=weekdays_mask([0, 3]),
    )
    days = [MON + timedelta(days=d) for d in (0, 3, 7, 10, 14)]
    assert [occurrence_index(chore, d) for d in days] == [0, 1, 2, 3, 4]
    assert [assignees_on(chore, d)[0].slug for d in days] == [
        "tempe",
        "elias",
        "mat",
        "tempe",
        "elias",
    ]


def test_weekly_index_when_start_is_midweek(household):
    chore = make(
        household,
        ["tempe"],
        recurrence="weekly",
        weekdays=weekdays_mask([0, 3]),
        starts_on=date(2026, 12, 2),  # Wednesday
    )
    # Thu 3rd is first, Mon 7th second, Thu 10th third.
    assert [occurrence_index(chore, date(2026, 12, d)) for d in (3, 7, 10)] == [0, 1, 2]


def test_rotation_skips_inactive_people(household):
    chore = make(household, ["aiden", "brian"], rotation=True)
    household["brian"].is_active = False
    household["brian"].save()
    chore.refresh_from_db()
    assert {assignees_on(chore, MON + timedelta(days=i))[0].slug for i in range(4)} == {"aiden"}


def test_shared_chore_goes_to_everyone(household):
    chore = make(household, ["tempe", "mat"])
    assert {p.slug for p in assignees_on(chore, TODAY)} == {"tempe", "mat"}


def test_chores_for_includes_completion(household):
    chore = make(household, ["elias"], title="Feed the cat")
    make(household, ["brian"], title="Not mine")
    ChoreCompletion.objects.create(
        chore=chore, profile=household["elias"], occurrence_date=TODAY, marked_done_at=FROZEN_NOW
    )
    (item,) = chores_for(household["elias"], TODAY)
    assert item.chore == chore and item.status == "pending" and item.is_done


# --- Seed --------------------------------------------------------------------------


def test_seed_chores_mock_only_and_once(settings):
    call_command("seed_chores")
    assert Chore.objects.count() == 6
    dishes = Chore.objects.get(title="Unload dishwasher")
    assert dishes.rotation and {p.slug for p in dishes.assignees.all()} == {"aiden", "brian"}
    plants = Chore.objects.get(title="Water plants")
    assert plants.weekday_labels == ["Mon", "Thu"]
    call_command("seed_chores")
    assert Chore.objects.count() == 6
    settings.HA_MODE = "live"
    with pytest.raises(CommandError):
        call_command("seed_chores")


def test_admin_form_maps_weekdays(household):
    chore = make(household, ["tempe"], recurrence="weekly", weekdays=weekdays_mask([1, 5]))
    form = ChoreForm(instance=chore)
    assert form.initial["days"] == [1, 5]
    data = {
        "title": "Water plants",
        "icon": "🪴",
        "points": 2,
        "assignees": [household["tempe"].pk],
        "recurrence": "weekly",
        "days": ["0", "3"],
        "starts_on": "2026-11-30",
        "requires_approval": "on",
        "is_active": "on",
    }
    form = ChoreForm(data, instance=chore)
    assert form.is_valid(), form.errors
    assert form.save().weekdays == weekdays_mask([0, 3])


# --- Kid view -----------------------------------------------------------------------


def test_kid_sees_todays_chores(client, household):
    make(household, ["elias"], title="Feed the cat", icon="🐈", points=2)
    make(household, ["elias"], title="Mondays only", recurrence="weekly", weekdays=1)
    enter_pin(client, "elias")
    html = client.get("/me").content.decode()
    assert "Your chores today" in html and "Feed the cat" in html
    assert "Mondays only" not in html  # today is Wednesday
    assert "0 of 1" in html


def test_parent_without_chores_has_no_panel(client, household):
    make(household, ["elias"])
    enter_pin(client, "scott")
    assert 'id="my-chores"' not in client.get("/me").content.decode()


def test_kid_without_chores_today_sees_none(client, household):
    make(household, ["elias"])
    enter_pin(client, "mat")
    assert "No chores today" in client.get("/me").content.decode()


def test_mark_done_needs_approval(client, household):
    chore = make(household, ["elias"], title="Feed the cat")
    enter_pin(client, "elias")
    html = mark(client, chore).content.decode()
    c = ChoreCompletion.objects.get()
    assert c.status == "pending" and c.occurrence_date == TODAY
    assert "Waiting for a parent" in html and "All done!" in html and "<html" not in html


def test_mark_done_without_approval_is_approved(client, household):
    chore = make(household, ["elias"], requires_approval=False)
    enter_pin(client, "elias")
    mark(client, chore)
    assert ChoreCompletion.objects.get().status == "approved"
    mark(client, chore, "undo")  # points are paid, so no undo
    assert ChoreCompletion.objects.count() == 1


def test_double_tap_records_once(client, household):
    chore = make(household, ["elias"])
    enter_pin(client, "elias")
    mark(client, chore)
    mark(client, chore)
    assert ChoreCompletion.objects.count() == 1


def test_undo_before_review(client, household):
    chore = make(household, ["elias"])
    enter_pin(client, "elias")
    mark(client, chore)
    mark(client, chore, "undo")
    assert not ChoreCompletion.objects.exists()


def test_cannot_undo_after_review(client, household):
    chore = make(household, ["elias"])
    ChoreCompletion.objects.create(
        chore=chore,
        profile=household["elias"],
        occurrence_date=TODAY,
        marked_done_at=FROZEN_NOW,
        status="approved",
        reviewed_by=household["scott"],
    )
    enter_pin(client, "elias")
    assert "Undo" not in client.get("/me").content.decode()
    mark(client, chore, "undo")
    assert ChoreCompletion.objects.count() == 1


def test_rejected_chore_can_be_done_again(client, household):
    chore = make(household, ["elias"])
    ChoreCompletion.objects.create(
        chore=chore,
        profile=household["elias"],
        occurrence_date=TODAY,
        marked_done_at=FROZEN_NOW,
        status="rejected",
    )
    enter_pin(client, "elias")
    assert "Try again" in client.get("/me").content.decode()
    mark(client, chore)
    assert ChoreCompletion.objects.get().status == "pending"


def test_cannot_mark_someone_elses_chore(client, household):
    chore = make(household, ["elias"])
    enter_pin(client, "brian")
    assert mark(client, chore).status_code == 403
    assert not ChoreCompletion.objects.exists()


def test_cannot_mark_off_turn_rotation(client, household):
    chore = make(household, ["aiden", "brian"], rotation=True)  # Wed = index 2 -> aiden
    enter_pin(client, "brian")
    assert mark(client, chore).status_code == 403
    client.get("/")  # back to family view ends the session
    enter_pin(client, "aiden")
    assert mark(client, chore).status_code == 200


def test_mark_needs_a_session(client, household):
    chore = make(household, ["elias"])
    response = client.post(f"/chores/{chore.pk}/mark", {"action": "done"})
    assert response["Location"] == "/"
    assert not ChoreCompletion.objects.exists()


def test_bad_action_and_unknown_chore(client, household):
    chore = make(household, ["elias"])
    enter_pin(client, "elias")
    assert mark(client, chore, "explode").status_code == 400
    assert client.post("/chores/9999/mark", {"action": "done"}, **HX).status_code == 404


def test_get_not_allowed(client, household):
    chore = make(household, ["elias"])
    assert client.get(f"/chores/{chore.pk}/mark").status_code == 405
