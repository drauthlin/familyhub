"""Parent sign-in on phones and laptops (milestone 14a, ADR 0005)."""

import io
from datetime import timedelta

import pytest
from django.core.management import CommandError, call_command
from django_otp.oath import totp
from django_otp.plugins.otp_totp.models import TOTPDevice
from django_otp_webauthn.models import WebAuthnCredential

from hub.accounts.models import LoginThrottle
from hub.audit.models import AuditLog
from hub.profiles.models import Profile

from .conftest import FROZEN_NOW, sign_in

pytestmark = pytest.mark.usefixtures("household", "frozen_now", "require_device")


@pytest.fixture
def require_device(settings):
    settings.KIOSK_REQUIRE_DEVICE = True  # phones and laptops are not enrolled screens


PASSWORD = "correct-horse-battery-staple"


def make_login(slug="kathleen", password=PASSWORD):
    call_command("parent_login", slug, "--password-stdin", stdin=io.StringIO(password + "\n"),
                 stdout=io.StringIO())  # fmt: skip
    return Profile.objects.get(slug=slug).user


def code_for(device, offset=0):
    value = totp(device.bin_key, t0=device.t0, step=device.step, digits=device.digits, drift=offset)
    return f"{value:06d}"


def actions(name):
    return list(AuditLog.objects.filter(action=name))


def at(monkeypatch, delta):
    monkeypatch.setattr("hub.core.clock.now", lambda: FROZEN_NOW + delta)


def password_login(client, username="kathleen", password=PASSWORD, **extra):
    return client.post("/account/login", {"username": username, "password": password, **extra})


@pytest.fixture
def kathleen_with_app():
    user = make_login()
    device = TOTPDevice.objects.create(user=user, name="Authenticator app", confirmed=True)
    return user, device


# --- Setting up an account ------------------------------------------------------------


def test_parent_login_command_links_profile_and_hashes_password():
    user = make_login("scott")
    assert user.username == "scott" and user.check_password(PASSWORD)
    assert user.is_superuser and user.is_staff  # Scott is the admin parent
    assert Profile.objects.get(slug="scott").user == user
    kathleen = make_login("kathleen")
    assert not kathleen.is_staff
    entry = actions("account.password_set")[0]
    assert PASSWORD not in str(entry.metadata) and PASSWORD not in entry.summary


@pytest.mark.parametrize("slug, password", [("brian", PASSWORD), ("kathleen", "short")])
def test_parent_login_command_refuses(slug, password):
    with pytest.raises(CommandError):
        make_login(slug, password)


def test_first_sign_in_only_opens_setup(client):
    make_login()
    response = password_login(client)
    assert response["Location"] == "/account/security"
    page = client.get("/account/security").content.decode()
    assert "finish setting up" in page
    # Parent tools wait until a second factor exists.
    assert client.get("/parent/chores")["Location"] == "/account/security"
    assert client.get("/admin/").status_code == 302


def test_set_up_authenticator_app_then_parent_tools_open(client):
    make_login()
    password_login(client)
    page = client.get("/account/security/app").content.decode()
    assert "otpauth://totp/" in page
    device = TOTPDevice.objects.get(confirmed=False)
    assert client.post("/account/security/app", {"code": "000000"}).status_code == 200
    device.refresh_from_db()
    device.throttle_reset()  # a wrong code makes the next try wait a second
    response = client.post("/account/security/app", {"code": code_for(device)})
    assert response["Location"] == "/account/security"
    device.refresh_from_db()
    assert device.confirmed
    assert actions("account.totp_set")

    page = client.get("/parent/chores")
    html = page.content.decode()
    assert page.status_code == 200
    assert 'class="remote"' in html and "css/remote.css" in html
    assert "Sign out" in html and "idle.js" not in html


# --- Signing in -----------------------------------------------------------------------


def test_password_then_code(client, kathleen_with_app):
    user, device = kathleen_with_app
    response = password_login(client, username="Kathleen", next="/parent/points")
    assert response["Location"] == "/account/login/code"
    assert client.get("/parent/chores")["Location"].startswith("/account/login")  # not yet

    client.post("/account/login/code", {"code": "000000"})
    assert LoginThrottle.objects.get(user=user).failures == 1
    device.refresh_from_db()
    device.throttle_reset()
    response = client.post("/account/login/code", {"code": code_for(device)})
    assert response["Location"] == "/parent/points"
    assert client.get("/parent/points").status_code == 200
    assert LoginThrottle.objects.get(user=user).failures == 0
    entry = actions("account.signin")[-1]
    assert entry.metadata == {"method": "password + code"} and entry.source == "pwa"


def test_passkey_only_account_cannot_use_password_alone(client):
    user = make_login()
    WebAuthnCredential.objects.create(user=user, name="iPhone", credential_id=b"cred-1",
                                      public_key=b"key", confirmed=True)  # fmt: skip
    response = password_login(client)
    assert "signs in with a passkey" in response.content.decode()


def test_wrong_password_locks_after_five(client, kathleen_with_app):
    user, _ = kathleen_with_app
    for _ in range(5):
        assert "match" in password_login(client, password="nope").content.decode()
    response = password_login(client)  # right password, but locked
    assert "Too many tries" in response.content.decode()
    assert len(actions("account.signin_failed")) == 5 and actions("account.locked")


def test_lockout_ends_after_fifteen_minutes(client, kathleen_with_app, monkeypatch):
    for _ in range(5):
        password_login(client, password="nope")
    at(monkeypatch, timedelta(minutes=16))
    assert password_login(client)["Location"] == "/account/login/code"


def test_unknown_user_gets_the_same_message(client):
    response = password_login(client, username="mallory")
    assert "match" in response.content.decode()
    assert not LoginThrottle.objects.exists()


def test_kids_cannot_sign_in(client, django_user_model):
    user = django_user_model.objects.create_user("brian", password=PASSWORD)
    Profile.objects.filter(slug="brian").update(user=user)
    assert "match" in password_login(client, username="brian").content.decode()


def test_logout(client, kathleen_with_app):
    user, _ = kathleen_with_app
    sign_in(client, user)
    client.post("/account/logout")
    assert client.get("/parent/chores")["Location"].startswith("/account/login")
    assert actions("account.signout")


# --- Sessions -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "steps, signed_in",
    [
        ([timedelta(minutes=29)], True),
        ([timedelta(minutes=31)], False),  # idle
        # Active all day still ends at 12 hours.
        ([timedelta(minutes=25 * i) for i in range(1, 29)] + [timedelta(minutes=725)], False),
    ],
)  # fmt: skip
def test_session_limits(client, kathleen_with_app, monkeypatch, steps, signed_in):
    user, _ = kathleen_with_app
    sign_in(client, user)
    for delta in steps[:-1]:
        at(monkeypatch, delta)
        assert client.get("/parent/chores").status_code == 200
    at(monkeypatch, steps[-1])
    assert (client.get("/parent/chores").status_code == 200) is signed_in


# --- Re-auth for sensitive changes -----------------------------------------------------------


def test_sensitive_changes_need_a_fresh_check(client, kathleen_with_app, household):
    user, device = kathleen_with_app
    sign_in(client, user, fresh=False)
    assert client.get("/parent/people").status_code == 200  # reading is fine
    response = client.get("/parent/people/brian/pin")
    assert response["Location"] == "/account/confirm?next=%2Fparent%2Fpeople%2Fbrian%2Fpin"
    response = client.post("/parent/screens/1/revoke")
    assert response["Location"] == "/account/confirm?next=%2Fparent%2Fscreens"

    response = client.post(
        "/account/confirm", {"code": code_for(device), "next": "/parent/people/brian/pin"}
    )
    assert response["Location"] == "/parent/people/brian/pin"
    response = client.post("/parent/people/brian/pin", {"pin": "4321", "confirm": "4321"})
    assert response.status_code == 302
    household["brian"].refresh_from_db()
    entry = actions("profile.pin_set")[-1]
    assert entry.source == "pwa" and entry.actor_label == "Kathleen"


def test_fresh_check_expires(client, kathleen_with_app, monkeypatch):
    user, _ = kathleen_with_app
    sign_in(client, user)
    at(monkeypatch, timedelta(minutes=11))
    assert client.get("/parent/people/brian/pin")["Location"].startswith("/account/confirm")


def test_kiosk_parent_tools_unchanged(client, settings):
    settings.KIOSK_REQUIRE_DEVICE = False
    client.post("/kiosk/pin/scott", {"pin": "1234"})
    html = client.get("/parent/people/brian/pin").content.decode()
    assert "Set Brian" in html or "PIN" in html
    assert 'class="kiosk' in client.get("/parent/chores").content.decode()


def test_parent_tools_need_sign_in_off_the_kiosk(client):
    response = client.get("/parent/chores")
    assert response["Location"] == "/account/login?next=/parent/chores"


# --- Passkeys ---------------------------------------------------------------------------------


def test_adding_a_passkey_needs_a_fresh_check(client, kathleen_with_app):
    user, _ = kathleen_with_app
    sign_in(client, user, fresh=False)
    response = client.post("/account/passkey/registration/begin/")
    assert response.status_code == 403 and response.json()["code"] == "reauth_required"

    sign_in(client, user, fresh=True)
    response = client.post("/account/passkey/registration/begin/")
    assert response.status_code == 200
    assert response.json()["rp"] == {"name": "Grant Family", "id": "localhost"}


def test_first_passkey_allowed_during_setup(client):
    make_login()
    password_login(client)
    assert client.post("/account/passkey/registration/begin/").status_code == 200


def fake_passkey(monkeypatch, credential):
    from django_otp_webauthn import helpers

    monkeypatch.setattr(helpers.WebAuthnHelper, "authenticate_complete",
                        lambda self, user, state, data: credential)  # fmt: skip


def test_passkey_sign_in(client, monkeypatch):
    user = make_login()
    credential = WebAuthnCredential.objects.create(
        user=user, name="iPhone", credential_id=b"cred-1", public_key=b"key", confirmed=True
    )
    fake_passkey(monkeypatch, credential)
    assert client.post("/account/passkey/authentication/begin/").status_code == 200
    response = client.post(
        "/account/passkey/authentication/complete/?next=/parent/points", {},
        content_type="application/json",
    )  # fmt: skip
    assert response.status_code == 200 and response.json()["redirect_url"] == "/parent/points"
    assert client.get("/parent/points").status_code == 200
    assert actions("account.signin")[-1].metadata == {"method": "passkey"}


def test_passkey_refused_when_locked(client, monkeypatch):
    user = make_login()
    credential = WebAuthnCredential.objects.create(
        user=user, name="iPhone", credential_id=b"cred-1", public_key=b"key", confirmed=True
    )
    LoginThrottle.objects.create(user=user, locked_until=FROZEN_NOW + timedelta(minutes=5))
    fake_passkey(monkeypatch, credential)
    client.post("/account/passkey/authentication/begin/")
    response = client.post(
        "/account/passkey/authentication/complete/", {}, content_type="application/json"
    )
    assert response.status_code == 403 and response.json()["code"] == "account_locked"
    assert client.get("/parent/chores")["Location"].startswith("/account/login")


def test_remove_passkey(client, kathleen_with_app):
    user, _ = kathleen_with_app
    credential = WebAuthnCredential.objects.create(
        user=user, name="iPhone", credential_id=b"cred-1", public_key=b"key", confirmed=True
    )
    sign_in(client, user, fresh=False)
    url = f"/account/security/passkeys/{credential.pk}/remove"
    assert client.post(url)["Location"].startswith("/account/confirm")
    sign_in(client, user)
    client.post(url)
    assert not WebAuthnCredential.objects.exists()
    assert actions("account.passkey_remove")


def test_cannot_remove_last_sign_in_method(client):
    user = make_login()
    credential = WebAuthnCredential.objects.create(
        user=user, name="iPhone", credential_id=b"cred-1", public_key=b"key", confirmed=True
    )
    client.force_login(user)
    session = client.session
    from hub.core import clock

    now = clock.now().timestamp()
    session.update({"otp_device_id": credential.persistent_id, "account_auth_at": now,
                    "account_seen": now, "account_reauth_at": now})  # fmt: skip
    session.save()
    response = client.post(f"/account/security/passkeys/{credential.pk}/remove")
    assert response.status_code == 400
    assert WebAuthnCredential.objects.exists()


# --- Admin and screen enrollment need the same sign-in ------------------------------------------


def test_admin_needs_a_second_factor(client):
    user = make_login("scott")
    client.force_login(user)  # password only
    assert client.get("/admin/")["Location"] == "/admin/login/?next=/admin/"
    assert client.get("/admin/login/?next=/admin/")["Location"] == "/account/login?next=/admin/"
    sign_in(client, user)
    assert client.get("/admin/").status_code == 200


def test_reset_factors_command(kathleen_with_app):
    user, _ = kathleen_with_app
    call_command("parent_login", "kathleen", "--password-stdin", "--reset-factors",
                 stdin=io.StringIO(PASSWORD + "\n"), stdout=io.StringIO())  # fmt: skip
    assert not TOTPDevice.objects.filter(user=user).exists()
    assert actions("account.reset")


def test_enrolled_kiosk_without_pin_goes_home(client):
    from hub.kiosk.models import KioskDevice

    _, token = KioskDevice.enroll("Front door", enrolled_by="test")
    client.cookies["fh_kiosk"] = token
    assert client.get("/parent/chores")["Location"] == "/"
