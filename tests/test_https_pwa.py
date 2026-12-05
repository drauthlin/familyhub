"""HTTPS settings, installable app and the limited database role (milestone 14b)."""

import importlib
import io
import os
from pathlib import Path

import psycopg
import pytest
from django.core.management import call_command
from django.db import connection

from .conftest import sign_in

ROOT = Path(__file__).resolve().parent.parent


# --- HTTPS settings ---------------------------------------------------------------------


def reload_settings(monkeypatch, **env):
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    import config.settings as settings_module

    return importlib.reload(settings_module)


def test_https_settings(monkeypatch):
    s = reload_settings(
        monkeypatch, DJANGO_DEBUG="1", HUB_HOSTNAME="hub.example.test", HUB_HTTPS="1"
    )
    assert s.SESSION_COOKIE_SECURE and s.CSRF_COOKIE_SECURE
    assert s.CSRF_TRUSTED_ORIGINS == ["https://hub.example.test"]
    assert s.SECURE_HSTS_SECONDS == 31_536_000
    assert not getattr(s, "SECURE_HSTS_INCLUDE_SUBDOMAINS", False)
    assert "hub.example.test" in s.ALLOWED_HOSTS
    assert s.OTP_WEBAUTHN_RP_ID == "hub.example.test"
    assert "https://hub.example.test" in s.OTP_WEBAUTHN_ALLOWED_ORIGINS


def test_plain_http_by_default(monkeypatch):
    monkeypatch.delenv("HUB_HTTPS", raising=False)
    s = reload_settings(monkeypatch, DJANGO_DEBUG="1")
    assert s.SESSION_COOKIE_SECURE is False and s.SECURE_HSTS_SECONDS == 0


@pytest.fixture(autouse=True)
def _restore_settings():
    yield
    import config.settings as settings_module

    importlib.reload(settings_module)


def test_caddy_config():
    caddyfile = (ROOT / "caddy" / "Caddyfile").read_text()
    assert "acme_dns {$CADDY_DNS_PROVIDER} {env.CADDY_DNS_TOKEN}" in caddyfile
    assert "flush_interval -1" in caddyfile  # live updates pass straight through
    assert "reverse_proxy web:8000" in caddyfile
    compose = (ROOT / "docker-compose.yml").read_text()
    assert 'profiles: ["https"]' in compose
    assert "FORWARDED_ALLOW_IPS: ${FORWARDED_ALLOW_IPS:-172.30.0.10}" in compose
    assert "ipv4_address: 172.30.0.10" in compose


# --- Installable app --------------------------------------------------------------------


def test_manifest(client):
    response = client.get("/manifest.webmanifest")
    assert response["Content-Type"] == "application/manifest+json"
    data = response.json()
    assert data["start_url"] == "/parent/" and data["display"] == "standalone"
    assert {i["sizes"] for i in data["icons"]} == {"192x192", "512x512"}
    assert any(i.get("purpose") == "maskable" for i in data["icons"])
    for icon in data["icons"]:
        name = icon["src"].removeprefix("/static/")
        assert (ROOT / "static" / name).exists()


def test_service_worker(client):
    response = client.get("/sw.js")
    body = response.content.decode()
    assert response["Content-Type"].startswith("text/javascript")
    assert response["Service-Worker-Allowed"] == "/"
    assert "no-cache" in response["Cache-Control"]
    assert '"/offline"' in body and "/static/css/remote.css" in body
    # Only static files and the offline page are cached, never signed-in pages.
    assert "cache.put" not in body


def test_offline_page(client):
    response = client.get("/offline")
    assert response.status_code == 200
    assert "Teleport" in response.content.decode()


@pytest.mark.usefixtures("household", "frozen_now")
def test_phone_pages_are_installable_kiosk_is_not(client, django_user_model):
    from hub.profiles.models import Profile

    user = django_user_model.objects.create_user("kathleen", password="x" * 16)
    Profile.objects.filter(slug="kathleen").update(user=user)
    sign_in(client, user)
    html = client.get("/parent/chores").content.decode()
    assert 'rel="manifest"' in html and "js/pwa.js" in html and "apple-touch-icon" in html
    client.logout()
    assert 'rel="manifest"' in client.get("/account/login").content.decode()
    assert 'rel="manifest"' not in client.get("/").content.decode()


# --- The app's limited database role ---------------------------------------------------------

APP_ROLE = "hub_app_test"
APP_PASSWORD = "app-role-test-password"


@pytest.fixture
def app_role(transactional_db, monkeypatch):
    db = connection.settings_dict
    monkeypatch.setenv(
        "APP_DATABASE_URL",
        f"postgres://{APP_ROLE}:{APP_PASSWORD}@{db['HOST']}:{db['PORT']}/{db['NAME']}",
    )
    yield db
    with connection.cursor() as cursor:
        cursor.execute(f"DROP OWNED BY {APP_ROLE}")
        cursor.execute(f"DROP ROLE IF EXISTS {APP_ROLE}")


def connect_as_app(db):
    return psycopg.connect(
        host=db["HOST"] or "localhost",
        port=db["PORT"] or 5432,
        dbname=db["NAME"],
        user=APP_ROLE,
        password=APP_PASSWORD,
        autocommit=True,
    )


def test_app_role_reads_and_writes_rows_but_cannot_drop_triggers(app_role):
    out = io.StringIO()
    call_command("ensure_app_db_role", stdout=out)
    call_command("ensure_app_db_role", stdout=io.StringIO())  # safe to run again
    assert APP_PASSWORD not in out.getvalue()

    with connect_as_app(app_role) as conn:
        conn.execute(
            "INSERT INTO audit_auditlog (occurred_at, action, summary, source, actor_label,"
            " target_type, target_id, metadata)"
            " VALUES (now(), 'test.row', 'x', 'system', 'test', '', '', '{}')"
        )
        assert conn.execute("SELECT count(*) FROM audit_auditlog").fetchone()[0] == 1
        with pytest.raises(psycopg.errors.RaiseException):
            conn.execute("UPDATE audit_auditlog SET summary = 'changed'")
        for statement in [
            "DROP TRIGGER audit_auditlog_no_update_delete ON audit_auditlog",
            "ALTER TABLE chores_pointstransaction DISABLE TRIGGER ALL",
            "TRUNCATE audit_auditlog",
            "CREATE TABLE sneaky (id int)",
        ]:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(statement)


def test_app_role_skips_when_app_uses_owner(transactional_db, monkeypatch):
    db = connection.settings_dict
    monkeypatch.setenv(
        "APP_DATABASE_URL",
        f"postgres://{db['USER']}:{db['PASSWORD']}@{db['HOST']}:{db['PORT']}/{db['NAME']}",
    )
    out = io.StringIO()
    call_command("ensure_app_db_role", stdout=out)
    assert "nothing to do" in out.getvalue()


def test_entrypoint_migrates_as_owner():
    script = (ROOT / "scripts" / "entrypoint.sh").read_text()
    assert 'DATABASE_URL="$MIGRATE_DATABASE_URL" python manage.py migrate' in script
    assert os.access(ROOT / "scripts" / "entrypoint.sh", os.R_OK)
