import pytest

from hub.integrations import homeassistant
from hub.integrations.ha_mock import MockHomeAssistant

pytestmark = pytest.mark.usefixtures("household")


@pytest.fixture
def kiosk_client(client, frozen_now):
    return client


def test_family_view_renders_clock_and_agenda(kiosk_client):
    response = kiosk_client.get("/")
    assert response.status_code == 200
    html = response.content.decode()
    assert "<html" in html
    assert "Grant Family" in html
    assert "<span data-clock-hm>10:30</span>" in html  # server-rendered clock
    assert "data-clock-period>AM</span>" in html
    assert "Wednesday, December 2" in html
    assert 'data-tz="America/New_York"' in html
    for summary in ["Early release from school", "Yoga", "1:1", "Camp Quest board call"]:
        assert summary in html
    assert "Dentist" not in html  # Monday's event is not today's
    assert "htmx-2.0.11.min.js" in html


def test_agenda_polls_the_partial(kiosk_client):
    html = kiosk_client.get("/").content.decode()
    assert 'hx-get="/kiosk/agenda"' in html
    assert 'hx-trigger="every 60s, live"' in html


def test_agenda_partial_is_a_fragment(kiosk_client):
    response = kiosk_client.get("/kiosk/agenda")
    assert response.status_code == 200
    html = response.content.decode()
    assert "<html" not in html
    assert 'id="agenda"' in html
    assert "Camp Quest board call" in html
    assert "data-clock" not in html


def test_person_color_is_applied(kiosk_client):
    html = kiosk_client.get("/kiosk/agenda").content.decode()
    assert "--who: #7C3AED" in html  # Kathleen's yoga


def test_offline_ha_shows_fallback(kiosk_client, monkeypatch):
    monkeypatch.setattr(homeassistant, "_mock_singleton", MockHomeAssistant(offline=True))
    response = kiosk_client.get("/")
    assert response.status_code == 200
    assert "Calendar is offline" in response.content.decode()


def test_empty_day(kiosk_client, monkeypatch):
    class NoEvents(MockHomeAssistant):
        def get_events(self, calendar_ids, start, end):
            return []

    monkeypatch.setattr(homeassistant, "_mock_singleton", NoEvents())
    assert "Nothing on the calendar today" in kiosk_client.get("/").content.decode()


def test_overflow_shows_more_count(kiosk_client, monkeypatch):
    from datetime import timedelta

    from hub.integrations.homeassistant import CalendarEvent

    class Busy(MockHomeAssistant):
        def get_events(self, calendar_ids, start, end):
            return [
                CalendarEvent(
                    "calendar.family",
                    f"Thing {n}",
                    start + timedelta(hours=8 + n),
                    start + timedelta(hours=8 + n, minutes=30),
                    False,
                )
                for n in range(11)
            ]

    monkeypatch.setattr(homeassistant, "_mock_singleton", Busy())
    html = kiosk_client.get("/").content.decode()
    assert "Thing 7" in html and "Thing 8" not in html
    assert "+ 3 more" in html


def test_only_get_allowed(kiosk_client):
    assert kiosk_client.post("/").status_code == 405
