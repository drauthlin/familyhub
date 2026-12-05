#!/bin/sh
set -e

# Apply migrations only when starting the web server, not for one-off commands
# like `docker compose run --rm web pytest`.
if [ "$1" = "uvicorn" ]; then
  if [ -n "${MIGRATE_DATABASE_URL:-}" ]; then
    # Migrations and the app role need the database owner; the app itself
    # then runs as the limited role in DATABASE_URL (it can't drop the
    # audit and points triggers).
    DATABASE_URL="$MIGRATE_DATABASE_URL" python manage.py migrate --noinput
    APP_DATABASE_URL="$DATABASE_URL" DATABASE_URL="$MIGRATE_DATABASE_URL" \
      python manage.py ensure_app_db_role
  else
    python manage.py migrate --noinput
  fi
  # Create any missing household profiles (never overwrites admin edits).
  # In mock mode, profiles without a PIN get the dev PIN 1234.
  if [ "${HA_MODE:-mock}" = "mock" ]; then
    python manage.py seed_profiles --dev-pins
    # Sample chores, only if there are none yet.
    python manage.py seed_chores
  else
    python manage.py seed_profiles
  fi
fi

exec "$@"
