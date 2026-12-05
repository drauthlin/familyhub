"""Swipeable kiosk pages (milestone 15): panels, fragment endpoint and pager shell."""

import pytest

pytestmark = pytest.mark.usefixtures("household")


@pytest.fixture
def kiosk_client(client, frozen_now):
    return client


@pytest.mark.parametrize("path", ["/week", "/lists/shopping", "/lists/notes"])
def test_standalone_pages_mark_their_home_link(kiosk_client, path):
    html = kiosk_client.get(path).content.decode()
    assert 'class="nav-button home-link"' in html
