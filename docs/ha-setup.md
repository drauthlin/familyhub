# Connecting Family Hub to Home Assistant

Family Hub runs fully on fixture data with `HA_MODE=mock` (the default). This guide switches it to the real Home Assistant (HA) at `http://192.168.20.11:8123`.

## 1. Create the `hub-service` user and token

1. In HA: **Settings → People → Users → Add user**. Name it `hub-service`. Do not make it an administrator, and turn on **Can only log in from the local network**.
2. Log in to HA as `hub-service` (a private browser window is easiest).
3. Open the profile (bottom left) → **Security** → **Long-lived access tokens → Create token**. Name it `family-hub` and copy it. HA shows the token only once.
4. Put it in `.env` on the Mac mini, and nowhere else:

   ```sh
   HA_MODE=live
   HA_URL=http://192.168.20.11:8123
   HA_TOKEN=<the token>
   ```

To revoke it later, delete the token from the same Security page. Family Hub never logs the token or shows it in errors.

## 2. Calendars (including Google)

Family Hub reads every `calendar.*` entity HA exposes. It never calls Google directly.

1. **Settings → Devices & services → Add integration → Google Calendar.** HA's guide walks through creating a Google Cloud OAuth client; this is a one-time setup inside HA.
2. Sign in with the Google account that owns or can see the family calendars. Each Google calendar becomes an entity.
3. Rename the entities (**Settings → Entities**) to match the household:

   | Google calendar | HA entity |
   |---|---|
   | Family (shared) | `calendar.family` |
   | Scott | `calendar.scott` |
   | Kathleen | `calendar.kathleen` |

   Colors come from the person who owns the calendar (`hub/integrations/fixtures/people.json` until profiles land in milestone 4). Shared-calendar events can be tagged with a trailing `[Name]`, for example `Dentist [Tempe]`, to show in that person's color.
4. Calendars Family Hub shouldn't show (holidays, work) can be hidden in HA or left unnamed; profile-based calendar selection comes in milestone 4.

Creating events from the kiosk uses HA's `calendar.create_event` action, which writes back to Google. The Google Calendar integration must have been set up with **read/write** access (HA asks during setup; read-only calendars reject new events). Parents can add to any calendar; kids can add only to `KIOSK_FAMILY_CALENDAR` (default `calendar.family`), and their name is added as a `[Name]` tag. Every added event is recorded in the audit log as `event.create`.

## 3. Weather

Family Hub reads one `weather.*` entity: its state for current conditions and `weather.get_forecasts` for today's high, low and chance of rain.

- HA's default Met.no integration usually creates `weather.forecast_home`. Set `HA_WEATHER_ENTITY=weather.forecast_home` in `.env`, or rename the entity to `weather.home`.
- Any weather integration that supports daily forecasts works.

## 4. Shopping list

The kiosk's shopping list is an HA to-do entity ([ADR 0003](decisions/0003-lists.md)).

1. **Settings → Devices & services → Add integration → Shopping List.** This creates `todo.shopping_list`. Or use a Google Tasks list through the Google Tasks integration.
2. If you use another entity, set `SHOPPING_LIST_ENTITY` in `.env`.
3. The `hub-service` user needs no extra permission: non-admin HA users can call `todo.*` actions.
4. Other tools (the HA app, Assist, a Discord bot with its own HA token) see the same list.

## 5. Network

- The `web` container must reach `192.168.20.11:8123`. OrbStack containers reach the LAN by default; if HA runs in a UTM VM on the same Mac, use the VM's bridged address, not `localhost`.
- Family Hub only connects to `HA_URL`. No other outbound calls.

## 6. Check it

```sh
docker compose up -d --build
curl -s http://localhost:8000/healthz
```

Expect `"ha": {"mode": "live", "ok": true, "detail": "API running."}`. If it says `HA rejected the token (401)`, re-create the token; if it says `unreachable` or `timed out`, check the URL and the network path. The kiosk keeps working when HA is down: the agenda says the calendar is offline and the weather tile says weather is unavailable.

Optional: `HA_TIMEOUT_SECONDS` (default 5) controls how long each HA request may take.
