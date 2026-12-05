"""Shopping list on the kiosk (milestone 8), backed by the HA to-do mock."""

import pytest

from hub.integrations.homeassistant import HomeAssistantError, get_adapter

pytestmark = pytest.mark.usefixtures("frozen_now")

LIST = "todo.shopping_list"
HX = {"HTTP_HX_REQUEST": "true"}


def items():
    return get_adapter().get_todo_items(LIST)


def post(client, **data):
    return client.post("/lists/shopping/items", data, **HX)


def by_summary(name):
    return next(i for i in items() if i.summary == name)


@pytest.mark.django_db
def test_page_shows_open_then_checked_items(client):
    html = client.get("/lists/shopping").content.decode()
    assert "Shopping list" in html
    assert html.index("Milk (2 gal)") < html.index("Paper towels")
    assert "Clear 2 checked" in html


@pytest.mark.django_db
def test_family_view_links_to_shopping(client):
    assert 'href="/lists/shopping"' in client.get("/").content.decode()


@pytest.mark.django_db
def test_add_item_returns_updated_partial(client):
    response = post(client, action="add", item="  Orange   juice ")
    html = response.content.decode()
    assert response.status_code == 200
    assert "<html" not in html and 'id="shopping-list"' in html
    assert "Orange juice" in html
    assert items()[-1].summary == "Orange juice"


@pytest.mark.django_db
def test_quick_add_hides_items_already_on_list(client):
    html = client.get("/lists/shopping").content.decode()
    assert "＋ Cheese" in html and "＋ Eggs" not in html  # Eggs is already on the list
    html = post(client, action="add", item="Cheese").content.decode()
    assert "＋ Cheese" not in html


@pytest.mark.django_db
@pytest.mark.parametrize(("text", "message"), [("   ", "Type something"), ("x" * 61, "under 60")])
def test_add_validation(client, text, message):
    before = len(items())
    html = post(client, action="add", item=text).content.decode()
    assert message in html
    assert len(items()) == before


@pytest.mark.django_db
def test_check_and_uncheck_by_uid(client):
    uid = by_summary("Eggs").uid
    post(client, action="check", uid=uid)
    assert by_summary("Eggs").status == "completed"
    post(client, action="uncheck", uid=uid)
    assert by_summary("Eggs").status == "needs_action"


@pytest.mark.django_db
def test_remove_and_clear_checked(client):
    post(client, action="remove", uid=by_summary("Bread").uid)
    assert "Bread" not in {i.summary for i in items()}
    post(client, action="clear")
    assert all(i.status == "needs_action" for i in items())
    assert "Clear" not in client.get("/lists/shopping").content.decode()


@pytest.mark.django_db
def test_unknown_action_is_rejected(client):
    assert post(client, action="drop_table").status_code == 400
    assert post(client, action="check").status_code == 400  # no uid


@pytest.mark.django_db
def test_without_htmx_redirects_back(client):
    response = client.post("/lists/shopping/items", {"action": "add", "item": "Tea"})
    assert response.status_code == 302 and response["Location"] == "/lists/shopping"
    assert items()[-1].summary == "Tea"


@pytest.mark.django_db
def test_items_endpoint_allows_only_get_and_post(client):
    # GET returns the items panel for live refresh (milestone 13).
    assert client.put("/lists/shopping/items").status_code == 405


@pytest.mark.django_db
def test_offline_list(client, monkeypatch):
    def down(*a, **kw):
        raise HomeAssistantError("down")

    monkeypatch.setattr(get_adapter(), "get_todo_items", down)
    html = client.get("/lists/shopping").content.decode()
    assert "offline" in html


@pytest.mark.django_db
def test_write_failure_shows_message(client, monkeypatch):
    def down(*a, **kw):
        raise HomeAssistantError("down")

    monkeypatch.setattr(get_adapter(), "add_todo_item", down)
    html = post(client, action="add", item="Tea").content.decode()
    assert "update the list" in html


@pytest.mark.django_db
def test_uses_configured_entity(client, settings):
    settings.SHOPPING_LIST_ENTITY = "todo.groceries"
    get_adapter().add_todo_item("todo.groceries", "Flour")
    html = client.get("/lists/shopping").content.decode()
    assert "Flour" in html and "Milk (2 gal)" not in html


@pytest.mark.django_db
def test_requires_enrolled_device_when_enforced(client, settings):
    settings.KIOSK_REQUIRE_DEVICE = True
    assert client.get("/lists/shopping").status_code in (302, 403)
    assert post(client, action="add", item="Tea").status_code in (302, 403)
