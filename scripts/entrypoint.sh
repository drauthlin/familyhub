#!/bin/sh
set -e

# Apply migrations only when starting the web server, not for one-off commands
# like `docker compose run --rm web pytest`.
if [ "$1" = "uvicorn" ]; then
  python manage.py migrate --noinput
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
