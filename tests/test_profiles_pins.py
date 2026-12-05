from datetime import datetime, timedelta

import pytest
from django.contrib.auth.hashers import check_password
from django.core.management import CommandError, call_command

from hub.kiosk.access import SESSION_PROFILE
from hub.kiosk.models import KioskDevice, hash_token
from hub.profiles.models import Profile
from hub.profiles.pins import verify_pin

from .conftest import FROZEN_NOW, NY, sign_in

pytestmark = pytest.mark.usefixtures("household")


@pytest.fixture
def at(monkeypatch):
    """Move the clock: at(datetime) freezes hub.core.clock there."""

    def move(moment):
        monkeypatch.setattr("hub.core.clock.now", lambda: moment)
        return moment

    move(FROZEN_NOW)
    return move


def enter_pin(client, slug, pin):
    return client.post(f"/kiosk/pin/{slug}", {"pin": pin})


# --- Profiles and seeding ----------------------------------------------------


def test_seed_creates_household_in_order(household):
    names = list(Profile.objects.values_list("display_name", flat=True))
    assert names == ["Scott", "Kathleen", "Aiden", "Brian", "Tempe", "Elias", "Mat"]
    assert household["scott"].is_admin and household["scott"].role == "parent"
    assert household["tempe"].is_kid
    assert household["kathleen"].calendar_entity == "calendar.kathleen"


def test_seed_never_overwrites_admin_edits(household):
    Profile.objects.filter(slug="tempe").update(color="#111111", avatar="🐉")
    call_command("seed_profiles", "--dev-pins", stdout=open("/dev/null", "w"))  # noqa: SIM115
    tempe = Profile.objects.get(slug="tempe")
    assert (tempe.color, tempe.avatar) == ("#111111", "🐉")
    assert Profile.objects.count() == 7


def test_dev_pins_refused_outside_mock(settings):
    settings.HA_MODE = "live"
    with pytest.raises(CommandError):
        call_command("seed_profiles", "--dev-pins")


def test_pin_is_hashed_never_raw(household):
    tempe = household["tempe"]
    tempe.set_pin("4821")
    tempe.save()
    stored = Profile.objects.get(pk=tempe.pk).pin_hash
    assert "4821" not in stored
    assert check_password("4821", stored)


@pytest.mark.parametrize("bad", ["123", "12345", "abcd", "12 4", "", None])
def test_pin_must_be_four_digits(household, bad):
    with pytest.raises(ValueError):
        household["tempe"].set_pin(bad)


# --- Lockout -----------------------------------------------------------------


def test_correct_pin(household, at):
    assert verify_pin(household["tempe"].pk, "1234").ok


def test_five_wrong_tries_lock_for_five_minutes(household, at):
    tempe = household["tempe"]
    lefts = [verify_pin(tempe.pk, "0000").attempts_left for _ in range(4)]
    assert lefts == [4, 3, 2, 1]
    fifth = verify_pin(tempe.pk, "0000")
    assert not fifth.ok and fifth.locked_for == timedelta(minutes=5)

    # Even the right PIN is refused while locked.
    at(FROZEN_NOW + timedelta(minutes=4, seconds=59))
    assert verify_pin(tempe.pk, "1234").locked_for is not None

    at(FROZEN_NOW + timedelta(minutes=5, seconds=1))
    assert verify_pin(tempe.pk, "1234").ok


def test_success_resets_failure_count(household, at):
    tempe = household["tempe"]
    for _ in range(3):
        verify_pin(tempe.pk, "0000")
    assert verify_pin(tempe.pk, "1234").ok
    assert Profile.objects.get(pk=tempe.pk).failed_pin_attempts == 0
    assert verify_pin(tempe.pk, "0000").attempts_left == 4


def test_lockout_is_per_profile(household, at):
    for _ in range(5):
        verify_pin(household["tempe"].pk, "0000")
    assert verify_pin(household["mat"].pk, "1234").ok


def test_profile_without_pin_cannot_open(household, at):
    Profile.objects.filter(slug="mat").update(pin_hash="")
    assert not verify_pin(household["mat"].pk, "1234").ok


# --- PIN pad and person view (HTTP) --------------------------------------------


def test_family_view_shows_everyone(client, at):
    html = client.get("/").content.decode()
    for name in ["Scott", "Kathleen", "Aiden", "Brian", "Tempe", "Elias", "Mat"]:
        assert f'<span class="person-name">{name}</span>' in html
    assert 'hx-get="/kiosk/pin/tempe"' in html
    assert "X-CSRFToken" in html


def test_pin_pad_renders(client, at):
    html = client.get("/kiosk/pin/tempe").content.decode()
    assert "Tempe" in html and "Enter your PIN" in html
    assert 'hx-post="/kiosk/pin/tempe"' in html


def test_right_pin_opens_person_view(client, at):
    response = enter_pin(client, "tempe", "1234")
    assert response.status_code == 204
    assert response["HX-Redirect"] == "/me"
    html = client.get("/me").content.decode()
    assert "Hi, Tempe!" in html
    assert "is-kid" in html
    assert 'data-idle-seconds="120"' in html


def test_wrong_pin_shows_tries_left(client, at):
    html = enter_pin(client, "tempe", "9999").content.decode()
    assert "4 tries left" in html
    assert client.session.get(SESSION_PROFILE) is None


def test_lockout_message_over_http(client, at):
    for _ in range(5):
        response = enter_pin(client, "tempe", "9999")
    assert "Try again in 5 minutes" in response.content.decode()
    assert "Try again in 5 minutes" in client.get("/kiosk/pin/tempe").content.decode()


def test_person_view_without_session_goes_home(client, at):
    response = client.get("/me")
    assert response.status_code == 302 and response["Location"] == "/"


def test_person_view_shows_own_and_family_events(client, at, household):
    # Monday 4:30 PM: Tempe's dentist (tagged), Kathleen's PTA, Scott's review.
    at(datetime(2026, 11, 30, 16, 30, tzinfo=NY))
    enter_pin(client, "tempe", "1234")
    html = client.get("/me").content.decode()
    assert "Dentist" in html
    assert "PTA meeting" not in html and "Architecture review" not in html


def test_kid_session_ends_after_two_idle_minutes(client, at):
    enter_pin(client, "tempe", "1234")
    at(FROZEN_NOW + timedelta(seconds=119))
    assert client.get("/me").status_code == 200  # activity refreshes the timer
    at(FROZEN_NOW + timedelta(seconds=119 + 121))
    response = client.get("/me")
    assert response.status_code == 302
    assert client.session.get(SESSION_PROFILE) is None


def test_parent_idle_limit_is_longer(client, at):
    enter_pin(client, "scott", "1234")
    assert 'data-idle-seconds="300"' in client.get("/me").content.decode()
    at(FROZEN_NOW + timedelta(seconds=150))
    assert client.get("/me").status_code == 200


def test_family_view_ends_person_session(client, at):
    enter_pin(client, "tempe", "1234")
    client.get("/")
    assert client.get("/me").status_code == 302


def test_pin_endpoints_reject_unknown_people(client, at):
    assert client.get("/kiosk/pin/nobody").status_code == 404


# --- Kiosk device enrollment (ADR 0002) ------------------------------------------


@pytest.fixture
def require_device(settings):
    settings.KIOSK_REQUIRE_DEVICE = True


@pytest.fixture
def parent(django_user_model):
    return django_user_model.objects.create_user(
        "scott", password="correct-horse-battery", is_staff=True
    )


@pytest.mark.usefixtures("require_device")
def test_unenrolled_screen_is_refused(client, at):
    for url in ["/", "/kiosk/agenda", "/kiosk/weather", "/kiosk/pin/tempe", "/me"]:
        response = client.get(url)
        assert response.status_code == 403, url
        assert "isn't set up" in response.content.decode()
    assert enter_pin(client, "tempe", "1234").status_code == 403


@pytest.mark.usefixtures("require_device")
def test_enroll_requires_a_parent_login(client, at):
    response = client.get("/kiosk/enroll")
    assert response.status_code == 302 and "/account/login" in response["Location"]


@pytest.mark.usefixtures("require_device")
def test_enrolled_screen_works_after_parent_logs_out(client, at, parent):
    sign_in(client, parent)
    response = client.post("/kiosk/enroll", {"name": "Front door"})
    assert response.status_code == 302
    cookie = response.cookies["fh_kiosk"]
    assert cookie["httponly"] and cookie["samesite"] == "Lax"
    device = KioskDevice.objects.get()
    assert device.name == "Front door" and device.enrolled_by == "scott"
    assert device.token_hash == hash_token(cookie.value)  # only the hash is stored
    assert cookie.value not in device.token_hash

    client.logout()
    client.cookies["fh_kiosk"] = cookie.value
    assert client.get("/").status_code == 200
    assert enter_pin(client, "tempe", "1234").status_code == 204


@pytest.mark.usefixtures("require_device")
def test_revoked_or_forged_device_is_refused(client, at, parent):
    sign_in(client, parent)
    token = client.post("/kiosk/enroll", {"name": "Front door"}).cookies["fh_kiosk"].value
    client.logout()

    client.cookies["fh_kiosk"] = "forged-token"
    assert client.get("/").status_code == 403

    KioskDevice.objects.update(is_active=False)
    client.cookies["fh_kiosk"] = token
    assert client.get("/").status_code == 403


@pytest.mark.usefixtures("require_device")
def test_unenroll(client, at, parent):
    sign_in(client, parent)
    token = client.post("/kiosk/enroll", {"name": "Front door"}).cookies["fh_kiosk"].value
    client.cookies["fh_kiosk"] = token
    client.post("/kiosk/unenroll")
    assert not KioskDevice.objects.get().is_active


def test_require_device_defaults_on_without_debug(monkeypatch):
    import importlib

    import config.settings as settings_module

    monkeypatch.setenv("DJANGO_DEBUG", "0")
    monkeypatch.setenv("DJANGO_SECRET_KEY", "test-secret-key-for-reload")
    monkeypatch.delenv("KIOSK_REQUIRE_DEVICE", raising=False)
    assert importlib.reload(settings_module).KIOSK_REQUIRE_DEVICE is True
    monkeypatch.setenv("DJANGO_DEBUG", "1")
    assert importlib.reload(settings_module).KIOSK_REQUIRE_DEVICE is False
