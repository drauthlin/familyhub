"""The birthday on the screen: greeting, attributes, endpoint, wiring (M16 stage C)."""

import html as htmllib
import re
from datetime import date
from pathlib import Path

import pytest

from hub.profiles.models import Profile
from hub.themes.models import ThemeOverride

pytestmark = pytest.mark.usefixtures("household", "frozen_now")  # Wed 2026-12-02: winter

CSS = Path("static/css/kiosk.css").read_text()
JS = Path("static/js/theme.js").read_text()


def born(slug, day=date(2014, 12, 2), show=True):
    Profile.objects.filter(slug=slug).update(birthday=day, show_birthday=show)


def enter_pin(client, slug, pin="1234"):
    return client.post(f"/kiosk/pin/{slug}", {"pin": pin})


def test_the_family_view_greets_the_birthday_person(client):
    born("brian")
    html = client.get("/").content.decode()
    assert 'data-theme="birthday"' in html
    assert "--bg:#170b2b" in html
    assert 'class="theme-greeting"' in html
    assert "Happy birthday Brian" in html
    assert 'data-theme-greeting="Happy birthday Brian"' in html
    assert "🎂🎈🎉" in html  # the motif next to the household name


def test_two_birthdays_name_both(client):
    born("aiden")
    born("brian")
    html = client.get("/").content.decode()
    assert "Happy birthday Aiden and Brian" in html


def test_no_greeting_on_an_ordinary_day(client):
    born("brian", date(2014, 12, 3))
    html = client.get("/").content.decode()
    assert 'class="theme-greeting"' not in html
    assert "data-theme-greeting" not in html
    assert 'data-theme="winter"' in html


def test_nobody_opted_out_is_greeted(client):
    born("brian", show=False)
    html = client.get("/").content.decode()
    assert "Happy birthday" not in html and 'data-theme="winter"' in html


def test_no_age_or_birth_year_reaches_the_screen(client):
    born("brian", date(2014, 12, 2))
    for path in ("/", "/week", "/kiosk/theme"):
        text = client.get(path).content.decode()
        assert "2014" not in text, path
        assert "years old" not in text.lower(), path


def test_names_are_escaped(client):
    Profile.objects.filter(slug="brian").update(display_name="Bri<b>an")
    born("brian")
    html = client.get("/").content.decode()
    assert "Happy birthday Bri&lt;b&gt;an" in html
    assert "Bri<b>an" not in html


def test_a_double_quote_in_a_name_cannot_break_the_greeting_attribute(client):
    Profile.objects.filter(slug="brian").update(display_name='Bri"an')
    born("brian")
    html = client.get("/").content.decode()
    assert 'data-theme-greeting="Happy birthday Bri&quot;an"' in html
    assert re.search(r'data-theme-greeting="([^"]*)"', html).group(0).count('"') == 2
    assert page_greeting(html) == 'Happy birthday Bri"an'
    assert page_greeting(html) == client.get("/kiosk/theme").json()["greeting"]


def test_a_manual_override_hides_the_greeting(client):
    born("brian")
    ThemeOverride.set("easter", None, by="Scott")
    html = client.get("/").content.decode()
    assert 'data-theme="easter"' in html
    assert "Happy birthday" not in html


def test_a_persons_own_view_keeps_their_theme_and_has_no_greeting_block(client):
    born("brian")
    Profile.objects.filter(slug="brian").update(theme="autumn")
    enter_pin(client, "brian")
    html = client.get("/me").content.decode()
    assert 'data-theme="autumn"' in html
    assert 'class="theme-greeting"' not in html


def test_another_persons_view_gets_the_birthday_look_without_the_greeting_block(client):
    born("brian")
    enter_pin(client, "aiden")
    html = client.get("/me").content.decode()
    assert 'data-theme="birthday"' in html
    assert 'class="theme-greeting"' not in html


def test_theme_endpoint_reports_the_greeting(client):
    born("brian")
    response = client.get("/kiosk/theme")
    assert response.json() == {"theme": "birthday", "greeting": "Happy birthday Brian"}


def test_theme_endpoint_stays_small_without_a_greeting(client):
    assert client.get("/kiosk/theme").json() == {"theme": "winter"}


def test_the_script_reloads_when_the_greeting_changes():
    assert "themeGreeting" in JS and "data.greeting" in JS


def test_the_greeting_has_styles_in_the_theme_section():
    section = CSS.split("Themes (milestone 16)", 1)[1]
    assert ".theme-greeting" in section


def page_greeting(html):
    """The page's data-theme-greeting value, or None when the attribute is absent."""
    found = re.search(r'data-theme-greeting="([^"]*)"', html)
    return htmllib.unescape(found.group(1)) if found else None


def assert_page_matches_endpoint(client, path, expect_greeting):
    page = page_greeting(client.get(path).content.decode())
    endpoint = client.get("/kiosk/theme").json().get("greeting")
    assert page == endpoint
    assert (page is not None) is expect_greeting


def test_the_page_greeting_always_matches_the_theme_endpoint(client):
    # family view on a birthday: present on both
    born("brian")
    assert_page_matches_endpoint(client, "/", True)
    assert page_greeting(client.get("/").content.decode()) == "Happy birthday Brian"

    # a person with their own theme: their theme wins, so absent on both
    Profile.objects.filter(slug="aiden").update(theme="autumn")
    enter_pin(client, "aiden")
    assert_page_matches_endpoint(client, "/me", False)

    # a person without one: the birthday look and the greeting, equal on both
    enter_pin(client, "scott")
    assert_page_matches_endpoint(client, "/me", True)

    # an ordinary day: absent on both
    born("brian", date(2014, 12, 3))
    assert_page_matches_endpoint(client, "/", False)
    assert_page_matches_endpoint(client, "/me", False)
