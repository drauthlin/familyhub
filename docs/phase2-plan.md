# Family Hub: Phase 2 plan

Status: approved by Scott (2026-12-04). Stack decision: [ADR 0001](decisions/0001-stack.md).

## 1. Stack verdict

Agree with Django + Postgres + HTMX + Docker on the Mac mini. Changes and flags (details in ADR 0001):

1. **SSE on ASGI/uvicorn, not Channels.** No Redis. HTMX polling until the SSE milestone.
2. **Vendor HTMX and Alpine**; no CDN (kiosk is on IoT VLAN; no new outbound calls).
3. **Weather from an HA `weather.*` entity**, not a weather API.
4. **HTTPS needed before PWA**: Caddy container; certificate approach gets its own ADR.
5. **PINs are kiosk-only.** Phones need a real Django login; the kiosk needs a parent-issued device cookie. Own ADR in the profiles milestone.
6. **uv** for dependencies (pip fallback is fine).

Network prerequisites for Scott (outside this repo, no action yet): a UniFi rule allowing IoT 40 (kiosk 192.168.40.10) to reach the app on the Mac (192.168.20.10) on 443; the app container must reach HA at 192.168.20.11:8123.

## 2. Repo layout

```
family-hub/
├── CLAUDE.md
├── README.md
├── pyproject.toml / uv.lock
├── Dockerfile
├── docker-compose.yml          # web + db (caddy added in the TLS milestone)
├── .env.example                # DJANGO_SECRET_KEY, DATABASE_URL, HA_MODE, HA_URL, HA_TOKEN, TIME_ZONE
├── docs/
│   ├── phase2-plan.md
│   └── decisions/0001-stack.md, 0002-..., ...
├── config/                     # Django project: settings.py, urls.py, asgi.py
├── hub/
│   ├── integrations/
│   │   ├── homeassistant.py    # THE adapter module: interface, dataclasses, factory get_adapter()
│   │   ├── ha_live.py          # REST/WebSocket implementation (imported only by homeassistant.py)
│   │   ├── ha_mock.py          # mock implementation
│   │   └── fixtures/           # people.json, calendars.json, todo.json, weather.json
│   ├── kiosk/                  # family view, clock, agenda (views, templates, partials)
│   ├── calendar/               # week view, create event
│   ├── lists/                  # shopping list, family notes
│   ├── chores/                 # Chore, ChoreCompletion, PointsTransaction, recurrence
│   ├── profiles/               # Profile, PIN auth, kiosk session timeout
│   ├── audit/                  # AuditLog + record() helper
│   └── adminpanel/             # parent admin view
├── static/
│   ├── css/kiosk.css           # tokens: person colors, type scale, 56px targets, night mode
│   └── vendor/htmx.min.js, alpine.min.js
├── templates/base.html, kiosk/…
└── tests/                      # mirrors hub/; conftest forces HA_MODE=mock and a frozen clock
```

**docker-compose services**

| Service | Image | Purpose |
|---|---|---|
| `web` | built from `Dockerfile` (python:3.13-slim + uv) | Runs migrations, seeds dev profiles from fixtures when `HA_MODE=mock`, then uvicorn on :8000. `restart: unless-stopped`, healthcheck on `/healthz` |
| `db` | `postgres:17` | Named volume `pgdata`, healthcheck with `pg_isready`; `web` waits for healthy |
| `caddy` (later) | `caddy:2` | TLS on 443, reverse-proxy to `web`. Added in the TLS milestone |

Tests: `docker compose run --rm web pytest`. Lint: `docker compose run --rm web ruff check .`

## 3. Home Assistant adapter

All HA access goes through `hub/integrations/homeassistant.py`. Views call `get_adapter()` and never import `ha_live` or `ha_mock`.

```python
# hub/integrations/homeassistant.py
@dataclass(frozen=True)
class CalendarInfo:   entity_id: str; name: str              # e.g. "calendar.family"
@dataclass(frozen=True)
class CalendarEvent:  calendar_id: str; uid: str | None; summary: str
                      start: datetime | date; end: datetime | date; all_day: bool
                      location: str = ""; description: str = ""
@dataclass(frozen=True)
class NewEvent:       summary: str; start: datetime | date; end: datetime | date
                      description: str = ""; location: str = ""
@dataclass(frozen=True)
class WeatherNow:     condition: str; temperature: float; unit: str
                      high: float | None; low: float | None; precip_chance: int | None
@dataclass(frozen=True)
class TodoItem:       uid: str; summary: str; status: Literal["needs_action", "completed"]
                      description: str = ""; due: date | None = None
@dataclass(frozen=True)
class AdapterHealth:  ok: bool; mode: Literal["mock", "live"]; detail: str = ""

class HomeAssistantAdapter(Protocol):
    def health(self) -> AdapterHealth: ...
    # Calendar
    def list_calendars(self) -> list[CalendarInfo]: ...
    def get_events(self, calendar_ids: Sequence[str], start: datetime, end: datetime) -> list[CalendarEvent]: ...
    def create_event(self, calendar_id: str, event: NewEvent) -> None: ...
    # Weather
    def get_weather(self, entity_id: str) -> WeatherNow | None: ...
    # To-do lists (used if ADR 0003 picks HA to-do for lists)
    def get_todo_items(self, list_id: str) -> list[TodoItem]: ...
    def add_todo_item(self, list_id: str, summary: str, description: str = "") -> None: ...
    def set_todo_status(self, list_id: str, uid: str, status: str) -> None: ...
    def remove_todo_item(self, list_id: str, uid: str) -> None: ...
    # Phase 3 hook, declared now so the boundary is clear; unused in Phase 2
    def call_service(self, domain: str, service: str, data: dict) -> dict | None: ...

class HomeAssistantError(Exception): ...   # live adapter wraps httpx errors; views show a "HA offline" state

def get_adapter() -> HomeAssistantAdapter:  # reads settings.HA_MODE ("mock" default | "live")
```

Live adapter mapping (later milestone): `GET /api/calendars/{entity}?start=&end=`, `POST /api/services/calendar/create_event`, `POST /api/services/weather/get_forecasts?return_response`, `POST /api/services/todo/get_items?return_response`, `todo.add_item / update_item / remove_item`. Token sent only as a header, redacted from logs and exceptions.

**Mock fixture data** (JSON; event times are stored as day-of-week offsets from the current Monday plus a local time, so "this week" is always populated; tests freeze the clock):

*People* (seed data for Profile; colors are distinct and color-blind-safe, checked in the CSS milestone)

| Person | Role | Color | Avatar | HA calendar |
|---|---|---|---|---|
| Scott | parent (admin) | blue `#2563EB` | 🧭 | `calendar.scott` |
| Kathleen | parent | purple `#7C3AED` | 🌻 | `calendar.kathleen` |
| Aiden | kid | green `#16A34A` | 🚀 | — |
| Brian | kid | orange `#EA580C` | ⚽ | — |
| Tempe | kid | pink `#DB2777` | 🦄 | — |
| Elias | kid | teal `#0D9488` | 🦖 | — |
| Mat | kid | amber `#CA8A04` | 🐢 | — |

Dev PINs in mock mode are all `1234` and are only seeded when `HA_MODE=mock`.

*Calendars and events this week* (about 18 events)

- `calendar.family`: Mon dentist (Tempe, 4:00 PM); Tue soccer practice (Brian, 5:30 PM); Wed Camp Quest board call (7:00 PM); Thu library day (all day); Fri pizza and movie night (6:30 PM); Sat Aiden's swim meet (9:00 AM); Sat grocery run (2:00 PM); Sun dinner at grandparents' (5:00 PM)
- `calendar.scott`: Mon architecture review (10:00 AM); Tue threat-model workshop (1:00 PM); Wed 1:1 (9:30 AM); Thu change advisory board (11:00 AM); Fri focus block (all morning)
- `calendar.kathleen`: Mon PTA meeting (6:30 PM); Wed yoga (6:00 AM); Thu parent-teacher conference for Elias (3:15 PM); Sat farmers market (8:00 AM); one multi-day event, Fri to Sun "Mat's school trip"

Kid-related family events carry the kid's name in the summary in the mock; matching events to people is by calendar first, then by an optional `[Name]` tag in the summary (a convention to confirm).

*Shopping list* (`todo.shopping_list`): milk (2 gal), eggs, bananas, peanut butter, bread, apples, cereal, chicken thighs, rice, paper towels; two items already completed.

*Weather* (`weather.home`): partly cloudy, 41°F, high 46, low 33, 20% precipitation.

*Chores* (local DB seed, not HA): Feed the cat (daily, Elias, 2 pts); Unload dishwasher (daily, rotates Aiden/Brian, 3 pts); Make bed (daily, Tempe and Mat, 1 pt); Take out trash and recycling (weekly Tue, Brian, 3 pts); Clean bathroom sink (weekly Sat, Aiden, 5 pts); Water plants (Mon/Thu, Tempe, 2 pts).

## 4. Data models

All tables have `created_at` / `updated_at`. Timestamps are UTC.

**Profile** (`profiles`)
- `id`, `slug` (unique), `display_name`, `role` (`parent` | `kid`), `is_admin` (bool, Scott)
- `color` (hex, validated, unique), `avatar` (emoji, or an image file later)
- `pin_hash` (Django `make_password`; never the raw PIN)
- `failed_pin_attempts` (int), `locked_until` (datetime, null): 5 failures sets a 5-minute lock
- `calendar_entity` (nullable, e.g. `calendar.scott`), `sort_order`, `is_active`
- `user` (OneToOne to Django `User`, nullable): only for people who log in on their own phone

**Chore** (`chores`)
- `id`, `title`, `description`, `icon` (emoji), `points` (positive int)
- `assignees` (M2M to Profile); `rotation` (bool: rotate through assignees by occurrence instead of all at once)
- `recurrence` (`once` | `daily` | `weekly`), `weekdays` (int bitmask Mon=1 … Sun=64; used when weekly), `due_time` (time, null)
- `starts_on` (date), `ends_on` (date, null), `requires_approval` (bool, default true), `is_active`
- `created_by` (FK Profile, parent)
- Occurrences are computed on read from these rules; no rows are pre-generated.

**ChoreCompletion** (`chores`)
- `id`, `chore` (FK), `profile` (FK, who did it), `occurrence_date` (date it satisfies)
- `status` (`pending` | `approved` | `rejected`), `marked_done_at`
- `reviewed_by` (FK Profile, parent, null), `reviewed_at`, `review_note`
- Unique on (`chore`, `profile`, `occurrence_date`)

**PointsTransaction** (`chores`), the "Points" model as an append-only ledger
- `id`, `profile` (FK), `delta` (int, +/−), `reason` (`chore_approved` | `manual_adjust` | `redeemed`)
- `completion` (OneToOne to ChoreCompletion, null; prevents double-awarding)
- `created_by` (FK Profile, null for system), `note`, `created_at`
- Balance = `Sum(delta)`; no stored balance to drift. Phase 3 spends points on screen time as negative rows.

**AuditLog** (`audit`)
- `id`, `occurred_at`, `actor` (FK Profile, SET_NULL), `actor_label` (name snapshot)
- `action` (dotted string, e.g. `chore.approve`, `pin.lockout`, `settings.update`, `event.create`)
- `target_type`, `target_id`, `summary` (human-readable), `metadata` (JSON, no secrets)
- `source` (`kiosk` | `pwa` | `admin` | `system`), `client_ip`
- Append-only: `save()` refuses updates, `delete()` raises, the Django admin is read-only. Written through one helper, `audit.record(...)`.

## 5. Milestones (one small PR each)

| # | PR | What ships | Tests |
|---|---|---|---|
| **1a** | Scaffold | CLAUDE.md, ADR 0001, pyproject/uv, Dockerfile, compose (web + db), settings from `.env`, `/healthz`, ruff config, adapter interface + mock skeleton | healthz, settings default to mock |
| **1b** | **Thinnest slice: kiosk family view** | `/` at 1920x1080: large clock (server time, ticked by ~10 lines of JS), date, today's agenda merged from all mock calendars, color dot per calendar owner, HTMX refresh of the agenda every 60 s, "HA offline" fallback | mock adapter returns this week's events; agenda filters to today, sorts all-day first then by time; view renders 200 with expected events; offline adapter shows fallback |
| 2 | Weather + night mode | Weather tile from `weather.home`; dims after 9 PM, wake on touch | night-mode boundary, weather absent |
| 3 | Live HA adapter (read) | `ha_live.py` for calendars + weather, token redaction, timeouts | contract tests against recorded HA JSON (no network) |
| 4 | Profiles + PIN | Profile model, seed, avatar row on family view, PIN pad, hashing, 5-try lockout, kid 2-minute idle timeout, kiosk device cookie (ADR 0002) | lockout, timeout, hash never stored raw |
| 5 | Audit log | Model, `record()`, read-only admin; log PIN lockouts | append-only enforcement |
| 6 | Calendar week view | 7-day grid of all calendars, per-person colors | week boundaries, multi-day events |
| 7 | Create event | Form → `calendar.create_event` through adapter; audited | mock records the call |
| 8 | Lists ADR + shopping list | ADR 0003 (HA to-do vs local), shopping list add/check/remove | per chosen backend |
| 9 | Family notes | Notes board | CRUD |
| 10 | Chores: model + kid view | Chore, recurrence engine, kid "my chores today" with big tap targets, mark done | recurrence across weeks, rotation |
| 11 | Approvals + points | Parent approval queue (parent PIN), PointsTransaction, balances on family view; audited | no double award, rejection path |
| 12 | Parent admin view | Manage profiles, PINs, chores, settings; all changes audited | parent-only access |
| 13 | SSE live updates | Async SSE endpoint fed by HA WebSocket events and the app's own writes; timers kept as a fallback | event fan-out with mock stream |
| 14 | TLS + PWA + remote parent tools | Caddy (ADR 0004 for certs and remote access), manifest, service worker, real parent login for phones and laptops (MFA or passkeys considered), Parent tools in a phone/laptop layout. Remote access stays off the internet: ADR 0004 compares UniFi Teleport/WireGuard on the UDM Pro, Tailscale and Cloudflare Tunnel, and Scott picks before anything is added (Scott, 2026-12-05) | manifest served, login required off-kiosk, parent-only remote pages |
| 15 | Swipeable kiosk pages | Home, Week, Shopping and Notes as full-screen pages with a tab bar; scroll-snap swiping, URL hash, idle return to Home (spec in `docs/superpowers/specs/2026-12-04-swipeable-pages-design.md`) | shell and lazy panels, read-only notes, device rule, standalone pages unchanged |
| 16A | Household themes | Seasonal and holiday looks for the kiosk (palette plus emoji motif, night mode still dims over them), computed holiday dates, a parent Themes page with override, 30-second preview and audit log (spec in `docs/superpowers/specs/2026-12-05-themes-design.md`) | registry readability and secular motifs, calendar rules, resolver, kiosk rendering, parent page |
| 16B | Per-person themes | A "My theme" picker on each person's view (kid-friendly short list), parent lock for kids from People, audit log (spec in `docs/superpowers/specs/2026-12-05-themes-design.md`) | resolution, picker, lock, kiosk session behavior |
| 16C | Birthdays and family events | Birthday theme with a first-name greeting on the family view (opt-in per person), `ThemeEvent` rows managed on the Themes page with yearly repeat, audit log (spec in `docs/superpowers/specs/2026-12-05-themes-design.md`) | date rules (Feb 29, year-spanning), resolution order, privacy, greeting rendering, parent forms |

## Dependencies to approve now (for milestone 1)

- Runtime: `django`, `psycopg[binary]`, `uvicorn`, `whitenoise`
- Dev: `pytest`, `pytest-django`, `ruff`
- Vendored static: `htmx.min.js` (Alpine arrives with milestone 4)
- Tooling: `uv`

`httpx` is requested at milestone 3; `websockets` at milestone 13. Anything else gets asked for at its milestone.

## Open questions

1. ~~Delivery~~ Answered: GitHub repo, one PR per milestone.
2. ~~Which calendars exist in HA?~~ Answered (2026-12-04): **none yet. The family has never used Home Assistant.** `docs/ha-setup.md` is now a from-scratch guide: install HA OS in a VM on the Mac mini, create the `hub-service` user, connect Google Calendar, and set up the family, Scott and Kathleen calendars. Kids don't get their own calendars for now; family events are tagged `[Name]`. The app keeps running on mock data until HA is set up.
3. ~~`[Name]` tag convention~~ Confirmed on PR #1.
4. Colors and avatars: still placeholders; the kids may want to pick (editable in the Django admin today).

## Roadmap: ideas for later (not in the Phase 2 milestones)

Added 2026-12-04 from Scott's requests. Each gets its own plan (and an ADR where it is an architecture choice) before it is built.

### Google Calendar

Already supported by design, with no Google code in this repo. HA's Google Calendar integration turns each Google calendar into a `calendar.*` entity, and this app reads and creates events through those entities (CLAUDE.md: calendars come from HA, not Google APIs). The work is HA setup plus docs:

- Add the Google Calendar integration in HA (a Google Cloud OAuth client, done once in HA).
- Name the entities `calendar.family`, `calendar.scott`, `calendar.kathleen`, and so on, or map them per profile in milestone 4.
- Event creation (milestone 7) writes through `calendar.create_event`, which HA passes on to Google.
- HA's Google Tasks integration exposes Google Tasks lists as `todo.*` entities, which makes it an option for the shopping list in ADR 0003.
- Deliverable: `docs/ha-setup.md`, written alongside milestone 3 (live adapter).

### Themes for holidays, events and seasons

Fits the current design: the kiosk styles are driven by CSS variables, so a theme is a named set of variables (background, panel, accent) plus optional decorations (an emoji or small SVG motif in the header).

- Theme sources: seasons, holidays the family chooses to mark, and personal events (birthdays from profiles, first day of school, Camp Quest week).
- Selection: automatic by date range, with a manual override in the parent admin view.
- Rules: per-person colors never change with the theme (CLAUDE.md), contrast stays readable at 6 feet, and night mode still dims over any theme.
- No new dependencies; theme definitions live in the database or a JSON file.
- **Per-person themes:** each person picks their own theme from "🎨 My theme" on their own view. Kids choose from Default and the four seasons; parents choose from all themes. The choice is stored on the profile and applies while that person's view is open after their PIN; the family view keeps the household theme. A parent can lock a kid onto the household theme from Parent tools, People.
- Suggested slot: Phase 2.5, after the parent admin view (milestone 12), since overrides need admin.
- **Status:** stages A, B and C (household themes, per-person themes with parent lock, birthdays and family events) are built as M16A, M16B and M16C. Spec: `docs/superpowers/specs/2026-12-05-themes-design.md`.

### Customizable screens and swiping between pages

- **Swipe between screens (built as M15).** The kiosk becomes a set of full-screen pages: Home (today), Week calendar, Lists, Chores. Swipe left and right, with dot indicators and large arrow buttons (no gesture-only navigation, because of the 56px touch-target rule). Built with CSS scroll-snap and a few lines of JS; no new dependency. Idle timeout returns to Home. Suggested as a small milestone once the week view (milestone 6) exists, so there is a second page to swipe to.
- **Customizable layout (later phase).** Pages made of widgets (clock, weather, agenda, chores, shopping list, notes, photos, countdowns) placed on a grid. Parents choose which pages exist, their order, and which widgets each holds, in the admin view; the layout is stored in Postgres. New widgets are small Django template partials registered in one place, so the app stays expandable without a front-end framework.
- **Per-person home screens (later phase).** After PIN switching, each person can get their own page set (for example, kids see big chore cards first).

### Discord (proposed, needs Scott's go-ahead)

The family coordinates on Discord and already uses a Claude bot there for the shopping list. ADR 0003 keeps the list in an HA to-do entity so the bot and the kiosk share it. Options for connecting, smallest first:

1. **Bot talks to HA directly (recommended first step).** Point the existing bot at `todo.shopping_list` through HA's REST API with its own HA user and token. If the bot is Claude-based, HA's Model Context Protocol Server integration can expose HA's Assist tools to it, including adding items to to-do lists. No code or network change in this repo; this milestone is docs plus a short how-to for the bot ("add milk", "what's on the list", "check off eggs").
2. **Hub posts to Discord through HA.** HA's Discord integration provides a `notify` action. The hub could ask HA to post things like "Brian added a sleepover on Saturday" or a morning agenda. The hub still only talks to HA, but it is a new outbound path, so it needs approval.
3. **Hub API for the bot.** A small token-protected endpoint (`/api/lists/shopping`) the bot calls instead of HA. Only worth it if the bot later needs hub-only data (chores, points, notes). Needs TLS (milestone 14) and a bot credential.
4. **Hub runs its own Discord bot.** Not recommended: a second bot, a new outbound connection and a new dependency.

**Where the list lives today (Scott, 2026-12-04):** a document in Kathleen's Claude project, which the bot reads and edits.

**Recommendation: make HA's `todo.shopping_list` the one source of truth.** It runs on the Mac mini (HA VM), is covered by HA backups, works when no chat is open, and is already what the kiosk, the HA app and Assist (including a local model later) use. The Claude project document then stops being the list.

How the bot reaches it depends on where the bot runs:

- **Bot runs on the Mac mini (recommended).** A small Discord bot process on the Mac mini talks to HA on the LAN with its own HA user and token (REST `todo.*` or HA's MCP Server integration). Its only outbound connection is to Discord, and it can use the Claude API or the local model. Nothing in HA is exposed to the internet.
- **Bot stays in claude.ai.** Claude would need a remote connector to HA's MCP server, so HA must be reachable from the internet (Nabu Casa or a tunnel). It works, but it puts HA on the internet; not recommended without that review.

**Moving over:** copy the current items into `todo.shopping_list` once (HA's to-do UI, or a one-off import), then point the bot at HA and retire the document. The bot itself lives outside this repo; building it or changing this repo for it needs Scott's go-ahead.
