# ADR 0001: Application stack

- Status: Accepted (Scott, 2026-12-04)
- Date: 2026-12-04
- Deciders: Scott

## Context

Family Hub is the touch UI in front of Home Assistant (HA) for one household. It runs on a Mac mini in Docker (OrbStack), is shown on a 1920x1080 touchscreen kiosk on the IoT VLAN, and is installed as a PWA on phones and iPads. HA does all integrations. The app owns only household data that HA does not: profiles, PINs, chores, points and the audit log. Traffic is tiny (one kiosk, under ten phones). The constraints that matter most are maintainability by one person, offline-tolerant LAN-only operation, and no new outbound network calls.

## Decision

Keep the default stack, with these specifics:

| Area | Choice |
|---|---|
| Language / runtime | Python 3.13 |
| Web framework | Django 6.1.x (current stable; built-in template partials suit HTMX fragments) |
| Database | PostgreSQL 17 (official image), psycopg 3 |
| App server | uvicorn (ASGI), one process |
| UI | Server-rendered Django templates, HTMX, a little Alpine.js. Both JS libs **vendored** into `static/vendor/`, never loaded from a CDN |
| Live updates | Phase 2 starts with HTMX polling (30 to 60 s). SSE via an async Django view comes in a later milestone. **No Django Channels, no Redis** |
| Static files | WhiteNoise |
| HA client | httpx (REST); websockets for the HA event stream when SSE lands |
| Packaging | uv with `pyproject.toml` and `uv.lock` |
| Tests / lint | pytest + pytest-django; ruff (lint and format) |
| Runtime | docker-compose on OrbStack, `restart: unless-stopped` |
| Time | Store UTC; render in `America/New_York` |
| Background work | None in Phase 2. Recurring chore occurrences are computed on read, not by a scheduler |

## Changes from the default, and why

1. **SSE instead of Channels.** Channels needs a channel layer (Redis) and a second programming model. For one kiosk and a few phones, an async SSE endpoint on uvicorn fed by a single HA WebSocket listener is enough. If we ever run more than one process, Postgres `LISTEN/NOTIFY` does the fan-out without adding Redis. Polling covers the first milestones, so this choice can wait until real need.
2. **Vendored front-end assets.** The kiosk sits on the IoT VLAN, and CLAUDE.md forbids new outbound calls. A CDN would be both.
3. **Weather comes from an HA `weather.*` entity** through the adapter, not from a weather API.
4. **HTTPS is required before the PWA milestone.** Service workers and PWA install need a secure context, and kids reach the app on 443. Plan: a Caddy container terminating TLS. Certificate approach (Caddy's internal CA with the root installed on family devices, or a real domain with DNS-01) gets its own ADR, because DNS-01 is a new outbound call.
5. **Phones need real authentication, not just PINs.** A PIN is fine on the shared kiosk. A PWA on a personal device needs a Django login (password now, passkeys later). The kiosk itself gets a parent-issued device cookie, so a random device on the Kids VLAN cannot open the family view. Details in a later ADR with the profiles milestone.
6. **uv** for dependency management (fast, single lockfile). Plain pip + `requirements.txt` is an acceptable fallback if Scott prefers.

## Consequences

- One container for the app, one for Postgres; a Caddy container joins later. No Redis, no Celery.
- Every HA call goes through `hub/integrations/homeassistant.py`; `HA_MODE=mock` is the default in dev and tests, so the whole app runs with no HA.
- Single uvicorn process means in-memory state (SSE subscribers) is acceptable; revisit if we scale out.
- Polling first means the kiosk can lag up to a minute behind HA until SSE lands.

## Alternatives considered

- **FastAPI + a JS front end (React/Svelte):** better for a heavy SPA, but two codebases and no admin. Rejected.
- **Home Assistant dashboards only (Lovelace / custom cards):** no good model for chores, points, approvals, or PIN-scoped views. Rejected as the UI; HA stays the engine.
- **SQLite:** would work at this scale, but Postgres is the stated default, gives `LISTEN/NOTIFY`, and matches Scott's other projects. Kept Postgres.
