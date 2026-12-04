# Family Hub — CLAUDE.md

A self-hosted family command center for the Grant household. It runs on a Mac mini and shows on a 24" touchscreen by the front door. Home Assistant (HA) is the integration engine; this repo is the face: the app the family actually touches.

## Household

* Parents: Scott (admin), Kathleen
* Kids: Aiden, Brian, Tempe, Elias, Mat
* Primarily Apple devices; everyone has a Google account.
* The younger kids have no personal devices yet. They get them once screen-time controls are proven.

## Architecture

```
Front-door kiosk (Chromium, 1920x1080 touch)  ─┐
Phones / iPads (installed PWA)                ─┼─> family-hub app (this repo) ──> Home Assistant REST + WebSocket API
                                               │        │                              │
                                               │        └── Postgres                   ├── Google Calendar / Tasks
                                               │                                       ├── UniFi Network (device block)
                                               │                                       └── Assist / Ollama (later)
```

* Host: Mac mini (Apple Silicon, 64 GB, macOS). The app runs in Docker (OrbStack) with docker-compose.
* Home Assistant OS: a UTM VM at `http://192.168.20.11:8123`.
* AdGuard Home: runs natively on the Mac at `192.168.20.10`. Out of scope for this repo, except reading its API in a later phase.
* Network: UniFi VLANs: Trusted 10, Servers 20, Kids 30, IoT 40 (the kiosk is at `192.168.40.10`), Guest 50. Kids can only reach this app on 443.

## Stack (default; confirm or challenge in your first plan)

* Django + Postgres, because Scott knows it well from other projects.
* Server-rendered UI with HTMX and a little Alpine.js, tuned for touch. Live updates via server-sent events (SSE) or Django Channels.
* PWA manifest, so phones and iPads can install it.
* pytest for tests; ruff for linting and formatting.

## Home Assistant integration rules

* All HA access goes through ONE adapter module (e.g. `hub/integrations/homeassistant.py`), behind an interface.
* Ship a mock adapter with fixture data (calendars, to-do lists, device states). The app must run fully with `HA_MODE=mock`. This is the default in dev and tests.
* Calendar data comes from HA calendar entities (`calendar.family`, `calendar.<person>`), not from Google APIs directly.
* Screen-time actions (UniFi client blocking) go ONLY through HA services. Never talk to the UDM Pro directly.

## Profiles and PINs

* Every person has a profile: name, color, avatar, role (parent | kid).
* The kiosk opens to a shared family view. Tapping a profile and entering a 4-digit PIN opens that person's view.
* Store PINs hashed (Django password hashers). Rate-limit attempts: lock out for 5 minutes after 5 wrong tries.
* Kid sessions on the kiosk time out after 2 minutes idle and return to the family view.
* A PIN is a convenience boundary for a shared screen, not real authentication. Anything that changes screen time or settings needs a parent PIN, and is audit-logged.

## UI rules (kiosk)

* Landscape 1920x1080. Touch targets at least 56px. No hover-only interactions.
* Readable from 6 feet away. Kid views use big type, icons and color, and assume early readers.
* Per-person colors are consistent everywhere.
* Night mode: dim after 9pm. Wake on touch.

## Security and secrets

* Secrets live only in `.env`, which is gitignored. Keep `.env.example` current.
* `HA_TOKEN` is a long-lived token for the `hub-service` HA user. Never log it.
* Don't add new outbound network calls beyond HA without asking Scott.
* Keep an audit log (who, what, when) for chore approvals, screen-time changes and settings changes.

## Working agreements

* Plan before building any new feature. Small PRs, one feature each.
* Every feature ships with tests that pass against the mock adapter.
* Ask before adding a dependency, changing the stack, or touching anything outside this repo.
* Keep `docs/decisions/` as short ADRs (one per stack or architecture choice).

## Phase 2 scope (current)

1. Kiosk shell: family view, clock, weather, today's agenda
2. Calendar: week view of all family calendars, per-person colors, create events (written through HA)
3. Lists: shopping list and family notes (HA to-do entities or local, decide in an ADR)
4. Chores: assign, recurring, kid marks done, parent approves, points
5. Profiles + PIN switching; parent admin view

## Not yet (later phases)

* Screen-time automation (chores unlock time, UniFi + AdGuard schedules): Phase 3
* Voice (HA Assist + local Ollama) and Claude API summaries: Phase 4
* Google Docs integration
