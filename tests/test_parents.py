"""Parent tools (milestone 12): access, chores, PINs, points, screens, activity."""

import pytest
from django.contrib.auth.hashers import check_password

from hub.audit.models import AuditLog
from hub.chores.models import Chore, PointsTransaction, weekdays_mask
from hub.kiosk.access import DEVICE_COOKIE
from hub.kiosk.models import KioskDevice
from hub.profiles.models import Profile

from .conftest import FROZEN_NOW

pytestmark = pytest.mark.usefixtures("household", "frozen_now")

PAGES = [
    "/parent/chores",
    "/parent/people",
    "/parent/points",
    "/parent/screens",
    "/parent/activity",
    "/parent/chores/new",
    "/parent/people/brian/pin",
]


def enter_pin(client, slug, pin="1234"):
    return client.post(f"/kiosk/pin/{slug}", {"pin": pin})


def actions(name):
    return list(AuditLog.objects.filter(action=name))


# --- Access -------------------------------------------------------------------------


@pytest.mark.parametrize("url", PAGES)
def test_needs_a_parent(client, url):
    # No parent view open and not an enrolled screen: sign in (ADR 0005).
    assert client.get(url)["Location"].startswith("/account/login?next=")
    enter_pin(client, "brian")
    assert client.get(url).status_code == 403


@pytest.mark.parametrize("url", PAGES)
def test_parent_can_open_every_page(client, url):
    enter_pin(client, "kathleen")
    assert client.get(url).status_code == 200


def test_kid_cannot_post_changes(client, household):
    enter_pin(client, "brian")
    r = client.post("/parent/points", {"kid": "brian", "delta": "10", "note": "me"})
    assert r.status_code == 403 and not PointsTransaction.objects.exists()


def test_parent_person_view_links_to_tools(client):
    enter_pin(client, "scott")
    assert 'href="/parent/"' in client.get("/me").content.decode()


def test_home_redirects_to_chores(client):
    enter_pin(client, "scott")
    assert client.get("/parent/")["Location"] == "/parent/chores"


# --- Chores -------------------------------------------------------------------------


def chore_data(household, **overrides):
    data = {
        "title": "Walk the dog",
        "icon": "🐕",
        "points": "3",
        "assignees": [household["aiden"].pk, household["brian"].pk],
        "recurrence": "weekly",
        "days": ["0", "2", "4"],
        "starts_on": "2026-12-02",
        "requires_approval": "on",
        "rotation": "on",
    }
    data.update(overrides)
    return data


def test_create_chore(client, household):
    enter_pin(client, "kathleen")
    r = client.post("/parent/chores/new", chore_data(household))
    assert r["Location"] == "/parent/chores"
    c = Chore.objects.get()
    assert c.weekdays == weekdays_mask([0, 2, 4]) and c.rotation and c.points == 3
    assert c.created_by == household["kathleen"]
    assert {p.slug for p in c.assignees.all()} == {"aiden", "brian"}
    (entry,) = actions("chore.create")
    assert entry.actor_label == "Kathleen" and entry.source == "kiosk"


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"title": ""}, "This field is required"),
        ({"days": []}, "Pick at least one day"),
        ({"assignees": []}, "This field is required"),
        ({"points": "99"}, "Select a valid choice"),
    ],
)
def test_chore_validation(client, household, overrides, message):
    enter_pin(client, "scott")
    r = client.post("/parent/chores/new", chore_data(household, **overrides))
    assert r.status_code == 200 and message in r.content.decode()
    assert not Chore.objects.exists()


def test_rotation_needs_two_people(client, household):
    enter_pin(client, "scott")
    r = client.post("/parent/chores/new", chore_data(household, assignees=[household["aiden"].pk]))
    assert "at least two people" in r.content.decode()


def test_edit_and_pause_chore(client, household):
    c = Chore.objects.create(title="Feed the cat", starts_on=FROZEN_NOW.date())
    c.assignees.set([household["elias"]])
    enter_pin(client, "scott")
    html = client.get(f"/parent/chores/{c.pk}").content.decode()
    assert 'value="Feed the cat"' in html
    client.post(
        f"/parent/chores/{c.pk}",
        chore_data(
            household,
            title="Feed the cat",
            recurrence="daily",
            days=[],
            rotation="",
            assignees=[household["elias"].pk],
            points="2",
        ),
    )
    c.refresh_from_db()
    assert c.recurrence == "daily" and not c.rotation and c.points == 2
    assert len(actions("chore.update")) == 1
    client.post(f"/parent/chores/{c.pk}/toggle")
    c.refresh_from_db()
    assert not c.is_active and len(actions("chore.pause")) == 1
    assert "(paused)" in client.get("/parent/chores").content.decode()
    client.post(f"/parent/chores/{c.pk}/toggle")
    c.refresh_from_db()
    assert c.is_active and len(actions("chore.resume")) == 1


# --- PINs ---------------------------------------------------------------------------


def test_parent_sets_kid_pin_never_logged(client, household):
    enter_pin(client, "kathleen")
    r = client.post("/parent/people/brian/pin", {"pin": "4826", "confirm": "4826"})
    assert r["Location"] == "/parent/people"
    brian = Profile.objects.get(slug="brian")
    assert check_password("4826", brian.pin_hash)
    (entry,) = actions("profile.pin_set")
    assert "4826" not in entry.summary and "4826" not in str(entry.metadata)


@pytest.mark.parametrize(
    ("pin", "confirm", "message"),
    [
        ("12", "12", "exactly 4 digits"),
        ("abcd", "abcd", "exactly 4 digits"),
        ("1111", "2222", "don&#x27;t match"),
    ],
)
def test_pin_validation(client, pin, confirm, message):
    enter_pin(client, "scott")
    r = client.post("/parent/people/brian/pin", {"pin": pin, "confirm": confirm})
    assert message in r.content.decode()
    assert not actions("profile.pin_set")


def test_only_admin_changes_another_parents_pin(client, household):
    enter_pin(client, "kathleen")
    assert client.get("/parent/people/scott/pin").status_code == 403
    assert (
        client.post("/parent/people/scott/pin", {"pin": "1111", "confirm": "1111"}).status_code
        == 403
    )
    assert client.get("/parent/people/kathleen/pin").status_code == 200  # her own
    client.get("/")
    enter_pin(client, "scott")  # admin
    assert (
        client.post("/parent/people/kathleen/pin", {"pin": "9999", "confirm": "9999"}).status_code
        == 302
    )


def test_unlock(client, household):
    tempe = household["tempe"]
    tempe.failed_pin_attempts = 5
    tempe.locked_until = FROZEN_NOW.replace(hour=23)
    tempe.save()
    enter_pin(client, "scott")
    assert "locked out" in client.get("/parent/people").content.decode()
    client.post("/parent/people/tempe/unlock")
    tempe.refresh_from_db()
    assert tempe.locked_until is None and tempe.failed_pin_attempts == 0
    assert len(actions("profile.unlock")) == 1


# --- Points -------------------------------------------------------------------------


def test_adjust_points(client, household):
    enter_pin(client, "scott")
    client.post("/parent/points", {"kid": "mat", "delta": "5", "note": "Helped with groceries"})
    client.post("/parent/points", {"kid": "mat", "delta": "-2", "note": "Left bike out"})
    assert PointsTransaction.objects.balance_for(household["mat"]) == 3
    entries = actions("points.adjust")
    assert len(entries) == 2 and {e.metadata["delta"] for e in entries} == {5, -2}
    html = client.get("/parent/points").content.decode()
    assert "Left bike out" in html and "Mat · ⭐ 3" in html


@pytest.mark.parametrize(
    "data",
    [
        {"kid": "mat", "delta": "5", "note": ""},
        {"kid": "scott", "delta": "5", "note": "x"},
        {"kid": "mat", "delta": "500", "note": "x"},
        {"kid": "mat", "delta": "0", "note": "x"},
    ],
)
def test_adjust_points_validation(client, data):
    enter_pin(client, "scott")
    assert client.post("/parent/points", data).status_code == 200
    assert not PointsTransaction.objects.exists()


# --- Screens and activity -------------------------------------------------------------


def test_revoke_screen_but_not_this_one(client, settings):
    hall, _ = KioskDevice.enroll("Hallway", enrolled_by="scott")
    front, token = KioskDevice.enroll("Front door", enrolled_by="scott")
    client.cookies[DEVICE_COOKIE] = token
    enter_pin(client, "scott")
    html = client.get("/parent/screens").content.decode()
    assert "Front door <em>(this screen)</em>" in html
    client.post(f"/parent/screens/{front.pk}/revoke")
    front.refresh_from_db()
    assert front.is_active
    client.post(f"/parent/screens/{hall.pk}/revoke")
    hall.refresh_from_db()
    assert not hall.is_active and len(actions("device.revoke")) == 1


def test_activity_shows_audit_log(client):
    enter_pin(client, "scott")
    client.post("/parent/points", {"kid": "mat", "delta": "1", "note": "Kind to sister"})
    html = client.get("/parent/activity").content.decode()
    assert "+1 points for Mat: Kind to sister" in html
