"""Create or update the limited database role the app runs as (ADR 0004 follow-up).

Run as the database owner. The app role can read and write rows but owns
nothing, so it can't drop or disable the append-only triggers on the audit log
and the points ledger, alter tables, or create new ones.

    APP_DATABASE_URL=postgres://hub_app:...@db:5432/hub  (the app's connection)
    DATABASE_URL=postgres://hub:...@db:5432/hub          (the owner, for this command)
"""

import os
from urllib.parse import unquote, urlsplit

from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from psycopg import sql

TABLE_PRIVILEGES = sql.SQL("SELECT, INSERT, UPDATE, DELETE")
SEQUENCE_PRIVILEGES = sql.SQL("USAGE, SELECT")


def app_credentials(url: str) -> tuple[str, str]:
    parts = urlsplit(url)
    user = unquote(parts.username or "")
    password = unquote(parts.password or "")
    if not user or not password:
        raise CommandError("APP_DATABASE_URL needs a user and a password.")
    return user, password


def statements(role: str, password: str, owner: str, database: str) -> list[sql.Composable]:
    r, o = sql.Identifier(role), sql.Identifier(owner)
    return [
        sql.SQL("ALTER ROLE {} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}").format(
            r, sql.Literal(password)
        ),
        sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(database), r),
        sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(r),
        sql.SQL("REVOKE CREATE ON SCHEMA public FROM {}").format(r),
        sql.SQL("GRANT {} ON ALL TABLES IN SCHEMA public TO {}").format(TABLE_PRIVILEGES, r),
        sql.SQL("GRANT {} ON ALL SEQUENCES IN SCHEMA public TO {}").format(SEQUENCE_PRIVILEGES, r),
        # Tables added by later migrations (run as the owner) get the same grants.
        sql.SQL(
            "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public GRANT {} ON TABLES TO {}"
        ).format(o, TABLE_PRIVILEGES, r),
        sql.SQL(
            "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public GRANT {} ON SEQUENCES TO {}"
        ).format(o, SEQUENCE_PRIVILEGES, r),
    ]


class Command(BaseCommand):
    help = "Create or update the app's limited database role (run as the owner)."

    def handle(self, *args, **options):
        url = os.environ.get("APP_DATABASE_URL", "")
        if not url:
            raise CommandError("Set APP_DATABASE_URL to the app's connection URL.")
        role, password = app_credentials(url)
        with connection.cursor() as wrapper:
            # The raw psycopg cursor: Django's debug query log never sees the password.
            cursor = wrapper.cursor
            cursor.execute("SELECT current_user, current_database()")
            owner, database = cursor.fetchone()
            if role == owner:
                self.stdout.write("The app already connects as the owner; nothing to do.")
                return
            cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [role])
            if cursor.fetchone() is None:
                cursor.execute(sql.SQL("CREATE ROLE {}").format(sql.Identifier(role)))
            for statement in statements(role, password, owner, database):
                cursor.execute(statement)
        # Never print the password.
        self.stdout.write(self.style.SUCCESS(f"Database role '{role}' is ready (rows only)."))
