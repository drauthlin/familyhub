#!/bin/sh
set -e

# Apply migrations only when starting the web server, not for one-off commands
# like `docker compose run --rm web pytest`.
if [ "$1" = "uvicorn" ]; then
  python manage.py migrate --noinput
fi

exec "$@"
