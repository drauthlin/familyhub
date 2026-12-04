from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from hub.integrations import homeassistant

NY = ZoneInfo("America/New_York")

# Wednesday 2026-12-02, 10:30 AM Eastern: mid-week, mid-morning.
FROZEN_NOW = datetime(2026, 12, 2, 10, 30, tzinfo=NY)


@pytest.fixture(autouse=True)
def _mock_ha(settings):
    """Every test runs against the mock adapter with the household time zone."""
    settings.HA_MODE = "mock"
    settings.TIME_ZONE = "America/New_York"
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
