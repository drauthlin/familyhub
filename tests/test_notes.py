"""Family notes (milestone 9): local model, notes board, family view preview."""

from datetime import date, timedelta

import pytest

from hub.lists.models import Note, expiry_date

from .conftest import FROZEN_NOW

pytestmark = pytest.mark.usefixtures("household", "frozen_now")

TODAY = FROZEN_NOW.date()
HX = {"HTTP_HX_REQUEST": "true"}


def enter_pin(client, slug, pin="1234"):
    return client.post(f"/kiosk/pin/{slug}", {"pin": pin})


def post(client, **data):
    return client.post("/lists/notes/items", data, **HX)


def note(household, slug="kathleen", text="Library books due Friday", **kw):
    return Note.objects.create(author=household[slug], text=text, **kw)


# --- Model ----------------------------------------------------------------------


def test_expiry_choices():
    assert expiry_date("day", TODAY) == TODAY
    assert expiry_date("week", TODAY) == TODAY + timedelta(days=7)
    assert expiry_date("keep", TODAY) is None


def test_current_hides_expired_and_puts_pinned_first(household):
    old = note(household, text="Old", expires_on=TODAY - timedelta(days=1))
    last_day = note(household, text="Last day", expires_on=TODAY)
    pinned = note(household, slug="scott", text="Pinned", pinned=True)
    current = list(Note.objects.current(TODAY))
    assert old not in current
    assert current[0] == pinned and last_day in current


def test_permissions(household):
    n = note(household, slug="brian", text="Mine")
    assert n.can_remove(household["brian"])
    assert not n.can_remove(household["tempe"])
    assert n.can_remove(household["kathleen"])
    assert not n.can_remove(None)
    assert Note.can_pin(household["scott"]) and not Note.can_pin(household["brian"])


# --- Board (read) ----------------------------------------------------------------


def test_anyone_can_read_the_board(client, household):
    note(household)
    html = client.get("/lists/notes").content.decode()
    assert "Library books due Friday" in html
    assert 'name="text"' not in html  # no compose form without a PIN
    assert "Remove" not in html
    assert "tap your name" in html


def test_family_view_previews_notes(client, household):
    note(household, text="Pizza night!", pinned=True)
    html = client.get("/").content.decode()
    assert 'id="notes-preview"' in html and "Pizza night!" in html


def test_preview_partial(client, household):
    for i in range(5):
        note(household, text=f"Note {i}")
    html = client.get("/lists/notes/preview").content.decode()
    assert html.count('class="preview-note"') == 3
    assert "<html" not in html


def test_person_view_links_to_notes(client):
    enter_pin(client, "tempe")
    assert 'href="/lists/notes"' in client.get("/me").content.decode()


# --- Writing ---------------------------------------------------------------------


def test_writing_needs_a_person_view(client):
    response = client.post("/lists/notes/items", {"action": "add", "text": "Hi"})
    assert response["Location"] == "/lists/notes"
    assert not Note.objects.exists()


def test_kid_posts_a_note(client, household):
    enter_pin(client, "tempe")
    html = client.get("/lists/notes").content.decode()
    assert 'name="text"' in html and 'name="pinned"' not in html
    html = post(client, action="add", text="  Feed   the fish ", expiry="day", pinned="on").content
    n = Note.objects.get()
    assert n.author == household["tempe"] and n.text == "Feed the fish"
    assert n.expires_on == TODAY and not n.pinned  # kids can't pin
    assert "Feed the fish" in html.decode()


def test_parent_posts_a_pinned_note_kept_until_removed(client, household):
    enter_pin(client, "scott")
    post(client, action="add", text="Wifi password is on the fridge", expiry="keep", pinned="on")
    n = Note.objects.get()
    assert n.pinned and n.expires_on is None


@pytest.mark.parametrize(
    ("text", "message"), [("   ", "Write something"), ("x" * 201, "under 200")]
)
def test_note_validation(client, text, message):
    enter_pin(client, "scott")
    assert message in post(client, action="add", text=text, expiry="week").content.decode()
    assert not Note.objects.exists()


def test_bad_expiry_rejected(client):
    enter_pin(client, "scott")
    assert post(client, action="add", text="Hi", expiry="forever").status_code == 400


def test_kid_removes_own_note_but_not_others(client, household):
    mine = note(household, slug="brian", text="Mine")
    theirs = note(household, slug="aiden", text="Theirs")
    enter_pin(client, "brian")
    html = client.get("/lists/notes").content.decode()
    assert html.count("✕ Remove") == 1
    assert post(client, action="remove", note=str(theirs.pk)).status_code == 403
    post(client, action="remove", note=str(mine.pk))
    assert list(Note.objects.all()) == [theirs]


def test_parent_pins_and_removes_any_note(client, household):
    n = note(household, slug="brian", text="Soccer cleats are in the car")
    enter_pin(client, "kathleen")
    post(client, action="pin", note=str(n.pk))
    n.refresh_from_db()
    assert n.pinned
    post(client, action="unpin", note=str(n.pk))
    n.refresh_from_db()
    assert not n.pinned
    post(client, action="remove", note=str(n.pk))
    assert not Note.objects.exists()


def test_kid_cannot_pin(client, household):
    n = note(household, slug="brian")
    enter_pin(client, "brian")
    assert post(client, action="pin", note=str(n.pk)).status_code == 403


@pytest.mark.parametrize("note_id", ["", "abc", "9999"])
def test_unknown_note(client, note_id):
    enter_pin(client, "scott")
    assert post(client, action="remove", note=note_id).status_code == 400


def test_unknown_action(client):
    enter_pin(client, "scott")
    assert post(client, action="explode").status_code == 400


def test_expired_note_disappears_from_board(client, household):
    note(household, text="Yesterday's news", expires_on=date(2026, 12, 1))
    assert "Yesterday" not in client.get("/lists/notes").content.decode()
