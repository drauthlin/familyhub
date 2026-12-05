from datetime import timedelta

import pytest
from django.db import connection, transaction
from django.db.utils import DatabaseError

from hub.audit import record
from hub.audit.models import AuditLog, AuditLogError
from hub.audit.service import REDACTED, _scrub
from hub.kiosk.models import KioskDevice
from hub.profiles.models import Profile

from .conftest import FROZEN_NOW, sign_in

pytestmark = pytest.mark.usefixtures("household", "frozen_now")


@pytest.fixture
def parent(django_user_model):
    return django_user_model.objects.create_superuser("scott", password="correct-horse-battery")


@pytest.fixture
def admin_client(client, parent):
    sign_in(client, parent)
    return client


# --- record() ----------------------------------------------------------------


def test_record_fills_who_what_when(household, rf):
    request = rf.get("/", REMOTE_ADDR="192.168.40.10")
    entry = record(
        "chore.approve",
        "Approved Make bed for Tempe",
        source="kiosk",
        actor=household["kathleen"],
        target=household["tempe"],
        metadata={"points": 1},
        request=request,
    )
    entry.refresh_from_db()
    assert entry.occurred_at == FROZEN_NOW
    assert entry.actor == household["kathleen"] and entry.actor_label == "Kathleen"
    assert (entry.target_type, entry.target_id) == ("profiles.profile", str(household["tempe"].pk))
    assert entry.client_ip == "192.168.40.10"
    assert entry.metadata == {"points": 1}


def test_record_defaults_actor_to_admin_user_or_system(rf, parent):
    request = rf.get("/")
    request.user = parent
    assert record("x.y", "s", source="admin", request=request).actor_label == "scott"
    assert record("x.y", "s", source="system").actor_label == "system"


@pytest.mark.parametrize(
    ("key", "redacted"),
    [
        ("pin", True),
        ("new_pin", True),
        ("pin_hash", True),
        ("HA_TOKEN", True),
        ("password", True),
        ("session_cookie", True),
        ("pin_changed", False),
        ("fields", False),
        ("spinner", False),
    ],
)
def test_secret_keys_are_redacted(key, redacted):
    scrubbed = _scrub({key: "value", "nested": [{key: "value"}]})
    assert (scrubbed[key] == REDACTED) is redacted
    assert (scrubbed["nested"][0][key] == REDACTED) is redacted


def test_non_json_values_are_stringified():
    assert _scrub({"when": FROZEN_NOW}) == {"when": str(FROZEN_NOW)}


# --- Append-only ---------------------------------------------------------------


def test_model_refuses_update_and_delete():
    entry = record("x.y", "original", source="system")
    entry.summary = "rewritten"
    with pytest.raises(AuditLogError):
        entry.save()
    with pytest.raises(AuditLogError):
        entry.delete()
    with pytest.raises(AuditLogError):
        AuditLog.objects.filter(pk=entry.pk).update(summary="rewritten")
    with pytest.raises(AuditLogError):
        AuditLog.objects.all().delete()


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE audit_auditlog SET summary = 'rewritten'",
        "DELETE FROM audit_auditlog",
    ],
)
def test_database_trigger_blocks_raw_sql(sql):
    record("x.y", "original", source="system")
    with (
        pytest.raises(DatabaseError, match="append-only"),
        transaction.atomic(),
        connection.cursor() as cursor,
    ):
        cursor.execute(sql)
    assert AuditLog.objects.get().summary == "original"


def test_deleting_a_profile_keeps_its_audit_rows(household):
    record("x.y", "about Mat", source="system", actor=household["mat"])
    Profile.objects.filter(slug="mat").delete()
    entry = AuditLog.objects.get()
    assert entry.actor_label == "Mat"


# --- Events --------------------------------------------------------------------


def test_pin_lockout_is_audited(client):
    for _ in range(5):
        client.post("/kiosk/pin/tempe", {"pin": "9999"}, REMOTE_ADDR="192.168.40.10")
    entry = AuditLog.objects.get(action="pin.lockout")
    assert "Tempe locked out for 5 minutes" in entry.summary
    assert entry.source == "kiosk" and entry.client_ip == "192.168.40.10"
    assert "9999" not in str(entry.metadata) and "9999" not in entry.summary


def test_wrong_pins_below_the_limit_are_not_audited(client):
    for _ in range(4):
        client.post("/kiosk/pin/tempe", {"pin": "9999"})
    assert not AuditLog.objects.exists()


def test_kiosk_enroll_and_unenroll_are_audited(admin_client):
    token = admin_client.post("/kiosk/enroll", {"name": "Front door"}).cookies["fh_kiosk"].value
    admin_client.cookies["fh_kiosk"] = token
    admin_client.post("/kiosk/unenroll")
    actions = list(AuditLog.objects.order_by("id").values_list("action", "actor_label"))
    assert actions == [("kiosk.enroll", "scott"), ("kiosk.unenroll", "scott")]
    assert all(token not in str(e.metadata) + e.summary for e in AuditLog.objects.all())


def test_kiosk_revoke_in_admin_is_audited(admin_client):
    device, _ = KioskDevice.enroll("Front door", enrolled_by="scott")
    url = f"/admin/kiosk/kioskdevice/{device.pk}/change/"
    response = admin_client.post(url, {"name": "Front door"})  # is_active unticked
    assert response.status_code == 302
    entry = AuditLog.objects.get()
    assert entry.action == "kiosk.revoke" and entry.summary == 'Revoked screen "Front door"'


def _profile_form(profile, **changes):
    data = {
        "display_name": profile.display_name,
        "slug": profile.slug,
        "role": profile.role,
        "color": profile.color,
        "avatar": profile.avatar,
        "calendar_entity": profile.calendar_entity,
        "sort_order": profile.sort_order,
        "is_active": "on",
        "user": "",
        "new_pin": "",
    }
    if profile.is_admin:
        data["is_admin"] = "on"
    data.update(changes)
    return data


def test_profile_pin_change_is_audited_without_the_pin(admin_client, household):
    tempe = household["tempe"]
    url = f"/admin/profiles/profile/{tempe.pk}/change/"
    response = admin_client.post(url, _profile_form(tempe, new_pin="4821"))
    assert response.status_code == 302
    entry = AuditLog.objects.get()
    assert entry.action == "profile.update"
    assert entry.summary == "Updated profile Tempe: set a new PIN"
    assert entry.metadata == {"fields": [], "pin_changed": True}
    assert "4821" not in str(entry.metadata) + entry.summary
    assert Profile.objects.get(pk=tempe.pk).pin_hash != tempe.pin_hash


def test_profile_field_change_is_audited(admin_client, household):
    tempe = household["tempe"]
    url = f"/admin/profiles/profile/{tempe.pk}/change/"
    admin_client.post(url, _profile_form(tempe, color="#BE185D"))
    entry = AuditLog.objects.get()
    assert entry.summary == "Updated profile Tempe: changed color"
    assert entry.metadata == {"fields": ["color"], "pin_changed": False}


def test_saving_without_changes_is_not_audited(admin_client, household):
    tempe = household["tempe"]
    admin_client.post(f"/admin/profiles/profile/{tempe.pk}/change/", _profile_form(tempe))
    assert not AuditLog.objects.exists()


def test_clear_lockout_action_is_audited(admin_client, household):
    Profile.objects.filter(slug="tempe").update(
        locked_until=FROZEN_NOW + timedelta(minutes=5), failed_pin_attempts=0
    )
    admin_client.post(
        "/admin/profiles/profile/",
        {"action": "clear_lockout", "_selected_action": [household["tempe"].pk]},
    )
    assert AuditLog.objects.get().action == "pin.lockout_cleared"
    assert Profile.objects.get(slug="tempe").locked_until is None


# --- Admin is read-only -----------------------------------------------------------


def test_audit_admin_lists_but_cannot_change(admin_client):
    entry = record("x.y", "visible entry", source="system")
    assert "visible entry" in admin_client.get("/admin/audit/auditlog/").content.decode()
    assert admin_client.get("/admin/audit/auditlog/add/").status_code == 403
    assert admin_client.get(f"/admin/audit/auditlog/{entry.pk}/delete/").status_code == 403
    response = admin_client.post(f"/admin/audit/auditlog/{entry.pk}/change/", {"summary": "x"})
    assert response.status_code == 403
    assert AuditLog.objects.get().summary == "visible entry"
