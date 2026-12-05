#!/bin/sh
# Back up the Family Hub Postgres database (custom-format pg_dump).
#
#   scripts/backup-db.sh
#
# Environment (all optional):
#   BACKUP_DIR  where backups go, absolute path       (default: $HOME/family-hub-backups)
#   KEEP        how many of the newest backups to keep (default: 14)
#
# The database user and name come from the db container's own environment,
# which docker-compose.yml fills from POSTGRES_USER / POSTGRES_DB (defaults
# hub / hub, overridden by .env). The dump runs inside the container over its
# local socket, so no password is read, passed or printed here.
# See docs/go-live.md ("Backups and restore").
set -eu

BACKUP_DIR=${BACKUP_DIR:-$HOME/family-hub-backups}
KEEP=${KEEP:-14}

# A relative BACKUP_DIR would resolve against the repo root (we cd there below),
# which is never what anyone means. Require an absolute path.
case $BACKUP_DIR in
  /*) ;;
  *)
    echo "backup: BACKUP_DIR must be an absolute path (got '$BACKUP_DIR')" >&2
    exit 2
    ;;
esac

# KEEP: digits only, at least 1, no leading zero (00 would delete everything,
# 08 is an octal error in shell arithmetic).
case $KEEP in
  '' | *[!0-9]* | 0*)
    echo "backup: KEEP must be a whole number of 1 or more with no leading zero (got '$KEEP')" >&2
    exit 2
    ;;
esac

# Run from the repo root so `docker compose` finds docker-compose.yml and .env,
# whatever directory this was started from (cron, launchd, a shell).
ROOT=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

if [ ! -d "$BACKUP_DIR" ]; then
  PARENT=$(dirname -- "$BACKUP_DIR")
  if [ ! -d "$PARENT" ]; then
    echo "backup: FAILED: $PARENT does not exist (external disk not mounted?). Not creating it." >&2
    exit 1
  fi
  (umask 077 && mkdir -m 700 -- "$BACKUP_DIR")
  echo "backup: created $BACKUP_DIR (mode 700)"
fi

STAMP=$(date +%Y%m%d-%H%M%S)
FINAL="$BACKUP_DIR/family-hub-$STAMP.dump"
PARTIAL="$FINAL.partial"

# Remove the unfinished file on any failure or interruption.
cleanup() { rm -f -- "$PARTIAL"; }
trap cleanup EXIT
trap 'exit 1' HUP INT TERM

umask 077

echo "backup: dumping database to $FINAL"
if ! docker compose exec -T db sh -c \
  'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' >"$PARTIAL"; then
  echo "backup: FAILED: pg_dump did not finish (is the db container running? try: docker compose ps)" >&2
  exit 1
fi

if [ ! -s "$PARTIAL" ]; then
  echo "backup: FAILED: the dump is empty" >&2
  exit 1
fi

# Prove the archive is readable by listing its contents inside the container.
if ! docker compose exec -T db pg_restore --list <"$PARTIAL" >/dev/null; then
  echo "backup: FAILED: pg_restore --list could not read the dump" >&2
  exit 1
fi

mv -- "$PARTIAL" "$FINAL"
SIZE=$(wc -c <"$FINAL" | tr -d ' ')
echo "backup: ok, $SIZE bytes, verified readable with pg_restore --list"

# Retention: names sort by timestamp, so keep the newest KEEP and delete the
# rest. Only files named exactly family-hub-YYYYmmdd-HHMMSS.dump are ever
# touched (renamed copies such as ...-pre-upgrade.dump are left alone).
find "$BACKUP_DIR" -maxdepth 1 -type f \
  -name 'family-hub-[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9][0-9][0-9].dump' |
  sort -r |
  tail -n +"$((KEEP + 1))" |
  while IFS= read -r old; do
    rm -f -- "$old"
    echo "backup: deleted old backup $old"
  done

echo "backup: done (keeping the newest $KEEP in $BACKUP_DIR)"
