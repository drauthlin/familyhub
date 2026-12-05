from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from django.core.management import call_command

from hub.integrations import homeassistant

NY = ZoneInfo("America/New_York")

# Wednesday 2026-12-02, 10:30 AM Eastern: mid-week, mid-morning.
FROZEN_NOW = datetime(2026, 12, 2, 10, 30, tzinfo=NY)


@pytest.fixture(autouse=True)
def _mock_ha(settings):
    """Every test runs against the mock adapter with the household time zone."""
    settings.HA_MODE = "mock"
    settings.KIOSK_REQUIRE_DEVICE = False  # device tests turn it on explicitly
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]  # fast tests
    settings.TIME_ZONE = "America/New_York"
    settings.LIVE_HA_EVENTS = False  # live-update tests start the listener themselves
    # Tests do not run collectstatic, so skip the hashed-manifest lookup.
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
    homeassistant.reset_adapter()
    yield
    homeassistant.reset_adapter()


@pytest.fixture
def frozen_now(monkeypatch):
    """Freeze hub.core.clock at FROZEN_NOW (no time-mocking dependency needed)."""
    monkeypatch.setattr("hub.core.clock.now", lambda: FROZEN_NOW)
    return FROZEN_NOW


@pytest.fixture
def household(db):
    """The seven household profiles from the people fixture, all with PIN 1234."""
    call_command("seed_profiles", "--dev-pins", stdout=open("/dev/null", "w"))  # noqa: SIM115
    from hub.profiles.models import Profile

    return {p.slug: p for p in Profile.objects.all()}


def sign_in(client, user, fresh=True):
    """Log a user in as if they used a second factor (ADR 0005)."""
    from django_otp.plugins.otp_totp.models import TOTPDevice

    from hub.core import clock

    device = TOTPDevice.objects.filter(user=user, confirmed=True).first()
    if device is None:
        device = TOTPDevice.objects.create(user=user, name="test", confirmed=True)
    client.force_login(user)
    session = client.session
    now = clock.now().timestamp()
    session["otp_device_id"] = device.persistent_id
    session["account_auth_at"] = now
    session["account_seen"] = now
    if fresh:
        session["account_reauth_at"] = now
    session.save()
    return device
