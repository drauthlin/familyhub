# Family Hub

The Grant household's command center: a touch kiosk by the front door (and later a PWA on phones) in front of Home Assistant. See [CLAUDE.md](CLAUDE.md) for the rules of the road, [docs/phase2-plan.md](docs/phase2-plan.md) for the current plan, and [docs/decisions/](docs/decisions/) for ADRs.

## Run it (mock mode, no Home Assistant needed)

```sh
docker compose up --build
```

Open <http://localhost:8000/> (the kiosk family view) or <http://localhost:8000/healthz>.

`HA_MODE=mock` is the default: calendars, weather and to-do lists come from `hub/integrations/fixtures/`, anchored to the current week. A `.env` file is optional in dev; copy `.env.example` to change anything.

To use the real Home Assistant, follow [docs/ha-setup.md](docs/ha-setup.md) and set `HA_MODE=live` with `HA_TOKEN` in `.env`.

## People, PINs and kiosk screens

On start the app creates any missing household profiles from `hub/integrations/fixtures/people.json`; it never overwrites changes made in the admin. In mock mode every profile without a PIN gets the dev PIN `1234`. Tap a person on the family view and enter their PIN to open their view; kids return to the family view after 2 minutes idle, parents after 5. Five wrong PINs lock that person for 5 minutes. See [ADR 0002](docs/decisions/0002-kiosk-trust-and-pins.md).

Parents manage chores, PINs, points and kiosk screens from **⚙️ Parent tools**, on their person view after their PIN, or from a phone or laptop after signing in. The Django admin at `/admin/` is still there for anything else. Create each parent's sign-in once with `docker compose exec web python manage.py parent_login scott` (and `kathleen`); see "Parent sign-in on phones and laptops" below. `createsuperuser` is not needed: the admin and screen enrollment both require a staff account with a passkey or authenticator app, and `parent_login` makes Scott (the admin profile) staff.

Security-relevant events (PIN lockouts, screen enrollment and revocation, profile and PIN changes) are written to an append-only audit log, readable in the admin under Audit logs.

With `DJANGO_DEBUG=0` (production), kiosk pages only work on an enrolled screen. On the kiosk, tap "Parent: set up this screen" (or open `/kiosk/enroll`), sign in as Scott with the password plus authenticator code (a staff account with a second factor is required), name the screen and enroll it, then sign out. Revoke screens under **Parent tools → Screens**. Full steps: [docs/go-live.md](docs/go-live.md), section 5.

## Parent sign-in on phones and laptops

Parent tools also work from a phone or laptop, behind a real sign-in (ADR 0005). Kids and the kiosk keep using PINs.

1. Create the sign-in once from the Mac mini: `docker compose exec web python manage.py parent_login scott` (or `kathleen`). It asks for a password of at least 12 characters and never shows or logs it.
2. Open `/account/login`, sign in with that password, and add a passkey (Face ID / Touch ID) on the **Sign-in methods** page. Adding an authenticator app as a backup is recommended. Parent tools open only after one of these is set up.
3. From then on, sign in with the passkey, or with the password plus a 6-digit code.

Rules: 5 wrong tries lock the account for 15 minutes. Sessions end after 12 hours, or 30 minutes idle. Changing a PIN, unlocking a profile, removing a screen or changing sign-in methods asks you to confirm with your passkey or a code if you haven't in the last 10 minutes. Every sign-in, failure, lockout and change to sign-in methods is in the audit log. The Django admin and kiosk screen enrollment use the same sign-in. A lost phone: `manage.py parent_login <name> --reset-factors`.

Passkeys need HTTPS on the hub's real hostname (`HUB_HOSTNAME`, see docs/remote-access.md). In development they also work on `http://localhost:8000`.

## Tests and lint

```sh
docker compose run --rm web pytest
docker compose run --rm web ruff check .
docker compose run --rm web ruff format --check .
```

Without Docker: `uv sync`, start a Postgres, set `DATABASE_URL` and `DJANGO_DEBUG=1`, then `uv run pytest`.

## Kiosk

Point Chromium on the kiosk at the app in kiosk mode, for example:

```sh
chromium --kiosk --window-size=1920,1080 http://<mac-mini>:8000/
```

The kiosk home is a set of swipeable pages: **Home, Week, Shopping and Notes**. Swipe sideways or tap the tabs along the top; the shared screen opens on Home and returns to it after 5 minutes untouched. Each page also keeps its own address (`/week`, `/lists/shopping`, `/lists/notes`) for phones and as the fallback if JavaScript is off. A person's own view (chores, points) is still behind their PIN.

Themes: the kiosk switches look by season and holiday by itself. A parent can override or preview one under Parent tools, then Themes. Definitions live in `hub/themes/registry.py`; adding a theme means adding a palette there (the tests check readability and that motifs are secular). Everyone can pick their own theme from "🎨 My theme" on their view (kids choose from Default and the seasons, parents from all); it shows only while their view is open, and a parent can lock a kid onto the house theme from Parent tools, People. Birthdays: a parent sets a birthday and turns the greeting on per person under Parent tools, People, then 🎂 Birthday (opt-in, off by default). On that day the family view switches to the Birthday theme and says "Happy birthday" with first names only; no age or birth year is shown on any kiosk screen, the family view, the audit log or `/kiosk/theme`; only the month and day are stored (the year is not kept at all; every birthday is saved against a fixed placeholder leap year), so the parent-only Birthday form takes a month and a day from two drop-downs (a Feb 29 birthday is marked on Feb 28 in non-leap years). Family events (first day of school, Camp Quest week) are added under Parent tools, Themes, Events: a name, first and last day, a theme, and "Every year". Order of precedence: manual theme, birthday, event, holiday, season; a person's own theme still wins on their own view.

Add the Mac mini's hostname or IP to `DJANGO_ALLOWED_HOSTS` in `.env`.

Night mode dims the screen from `KIOSK_NIGHT_START` to `KIOSK_NIGHT_END` (default 21:00 to 06:00). The first touch at night only wakes the screen; it stays bright for `KIOSK_WAKE_SECONDS` (default 60) after the last touch. Weather comes from the HA entity in `HA_WEATHER_ENTITY` (default `weather.home`) and refreshes every 10 minutes. For HTTPS on `https://hub.hladkygrant.com` (Caddy, Let's Encrypt via Cloudflare DNS), the installable phone app and access over UniFi Teleport, follow [docs/remote-access.md](docs/remote-access.md). Without it, the app listens on port 8000 over plain HTTP, which is fine for development.

### Going live

Taking this from the MacBook to the Mac mini and the front-door screen (host setup, HTTPS, live Home Assistant, the kiosk computer, a touch acceptance test, backups and restore, updating) is one checklist: [docs/go-live.md](docs/go-live.md). Back up the database with `scripts/backup-db.sh`.

### Live updates

Open screens keep one server-sent events connection to `/live/events`. When something changes, the server sends only a topic name (`shopping`, `notes`, `points`, `calendar`, `weather`) and each panel re-fetches itself through its normal view, so no data travels over the stream and access checks stay where they were. Changes come from two places: this app's own writes (notes, points, shopping list, new events) and Home Assistant's WebSocket event stream (`state_changed` for the shopping list, weather and calendar entities), which one background task listens to and reconnects with backoff. Calendar entities only change state when an event starts or ends, so an event added in Google still shows up through the agenda's 60-second timer. All timers stay on as a fallback. `/healthz` reports the number of connected screens and the HA stream state. Turn it off with `LIVE_UPDATES=0`.

## Layout

| Path | What |
|---|---|
| `config/` | Django project settings, URLs, ASGI |
| `hub/integrations/homeassistant.py` | The one HA adapter interface + `get_adapter()` |
| `hub/integrations/ha_mock.py` | Mock adapter; fixtures in `hub/integrations/fixtures/` |
| `hub/integrations/ha_live.py` | Live adapter (HA REST API); contract-tested against `tests/ha_responses/` |
| `hub/core/` | Clock and health check |
| `hub/kiosk/` | Family, week and person views, PIN pad, night mode, kiosk device enrollment |
| `hub/lists/` | Shopping list (HA to-do entity) and family notes (local `Note` model), ADR 0003 |
| `hub/chores/` | Chores, recurrence engine (`schedule.py`), kid "mark done"; sample chores seeded in mock mode |
| `hub/parents/` | Parent tools on the kiosk (parent PIN): chores, PINs, points, screens, activity |
| `hub/profiles/` | Profile model, PIN hashing and lockout, `seed_profiles` command |
| `hub/audit/` | Append-only audit log; write entries with `hub.audit.record()` |
| `static/vendor/` | Vendored HTMX (no CDNs) |
