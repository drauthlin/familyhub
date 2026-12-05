# Setting up Home Assistant for Family Hub (from scratch)

Family Hub runs fully on fixture data with `HA_MODE=mock` (the default), so nothing here is needed to try the kiosk. This guide takes a household that has **never used Home Assistant (HA)** to a working setup on the Mac mini, then switches Family Hub to it.

Plan on an evening. Steps 1 to 3 are the bulk of it; the rest is a few clicks each.

**What you end up with**

| Piece | Where | Used for |
|---|---|---|
| Home Assistant OS | VM on the Mac mini, `http://192.168.20.11:8123` | Integration engine |
| `hub-service` user + token | HA | The only login Family Hub uses |
| Google Calendar integration | HA | `calendar.family`, `calendar.scott`, `calendar.kathleen` |
| Shopping List integration | HA | `todo.shopping_list` |
| Met.no weather | HA (added automatically) | `weather.forecast_home` |

## 1. Install Home Assistant OS on the Mac mini

CLAUDE.md puts HA in a **UTM** VM on the Servers VLAN. HA's own macOS guide recommends VirtualBox and treats UTM as the option for people comfortable with VMs; either works, and the steps below are for UTM.

1. Install [UTM](https://mac.getutm.app/).
2. From the [HA OS releases](https://github.com/home-assistant/operating-system/releases), download the latest **`haos_generic-aarch64-<version>.qcow2.xz`** (Apple Silicon) and unpack it, so you have a `.qcow2` file.
3. In UTM: **Create a New Virtual Machine → Virtualize → Linux**. Skip the ISO/boot image. Give it **4 GB RAM and 2 CPU cores** (HA's minimum is 2 GB and 2 cores; more helps once voice arrives in Phase 4).
4. Before first boot, open the VM's settings:
   - **Drives:** delete the empty drive UTM created, then **Import** the `.qcow2` as a VirtIO drive. Resize it to at least 32 GB.
   - **Network:** **Bridged (Advanced)**, on the Mac mini's wired interface. HA must get its own address on the LAN.
   - **System/QEMU:** make sure UEFI boot is on (it is by default for new Linux VMs).
5. Start the VM. After a few minutes HA prints its address on the VM console.
6. In the UniFi controller, give the VM's MAC address a **fixed IP of `192.168.20.11`** on the Servers VLAN (20), then restart the VM.
7. Set the VM to start when the Mac mini starts (UTM: VM settings → **Start on launch**, and add UTM to macOS Login Items).

If UTM gives you trouble, the [community guide for HA OS on Apple Silicon](https://community.home-assistant.io/t/guide-home-assistant-on-apple-silicon-mac-using-ha-os-aarch64-image/444785) and HA's [macOS install page](https://www.home-assistant.io/installation/macos/) (VirtualBox) cover the same ground.

## 2. Onboarding (first login)

1. Open `http://192.168.20.11:8123` from a computer on the Trusted VLAN.
2. Create **your own owner account** (Scott). This is the admin account; Family Hub never uses it.
3. Set the home location, time zone (**America/New_York**) and units. The location is what the default weather uses.
4. Skip any devices HA discovers for now.
5. **Settings → System → Backups:** turn on automatic backups. HA holds the shopping list, so it's worth backing up.

## 3. Calendars: Google Calendar through HA

Family Hub reads and writes calendars only through HA; it never calls Google itself.

### 3a. Decide the calendars (in Google)

Family Hub expects three calendars. Set them up in Google Calendar first:

| Google calendar | Owner | Shared with | HA entity |
|---|---|---|---|
| **Family** (new, shared) | Scott | Kathleen, "Make changes to events" | `calendar.family` |
| **Scott** (Scott's main calendar) | Scott | — | `calendar.scott` |
| **Kathleen** (Kathleen's main calendar) | Kathleen | Scott, "Make changes to events" | `calendar.kathleen` |

- HA connects with **one** Google account (Scott's), so Kathleen shares her calendar with it. Use "Make changes to events" if parents should add events to her calendar from the kiosk; "See all event details" makes it read-only.
- Kids don't need their own calendars. Their events go on **Family** with a trailing `[Name]` tag, for example `Dentist [Tempe]`, and show in their color. Kids adding events from the kiosk get the tag automatically.

### 3b. Create Google OAuth credentials (one time)

HA needs its own Google OAuth client. Follow HA's [Google Calendar page](https://www.home-assistant.io/integrations/google/); in short:

1. In the [Google Cloud console](https://console.cloud.google.com/), create a project (for example `grant-home-assistant`).
2. **APIs & Services → Library → Google Calendar API → Enable.**
3. **Google Auth Platform:** set an app name and support email, audience **External**, and add `home-assistant.io` as an authorized domain.
4. Under **Audience**, either **Publish app** or add your Google account as a test user. In testing mode the sign-in expires every 7 days, so publishing is easier. (It is still private to you; Google just shows an "unverified app" warning when you sign in.)
5. **Clients → Create client → Web application**, with the authorized redirect URI exactly `https://my.home-assistant.io/redirect/oauth`.
6. Copy the **Client ID** and **Client secret**. The secret is shown only once.

### 3c. Add the integration in HA

1. **Settings → Devices & services → Add integration → Google Calendar.** Paste the Client ID and secret when asked.
2. Sign in as Scott, click through the "unverified app" warning, and allow access. Leave the access level at **Read/Write** (the integration's options can change it later; changing it means signing in again). The kiosk needs write access to add events.
3. Each calendar becomes an entity. Main calendars are often named after the email address, so rename the entity IDs (**Settings → Entities →** the calendar **→ ⚙ → Entity ID**):
   - Family → `calendar.family`
   - Scott's main calendar → `calendar.scott`
   - Kathleen's → `calendar.kathleen`
4. Disable calendars Family Hub shouldn't show (holidays, birthdays, work). Family Hub reads every enabled `calendar.*` entity.

If your entity names differ, set each person's calendar in the Django admin (`/admin/`, **Profiles → calendar entity**), and set `KIOSK_FAMILY_CALENDAR` in `.env` for the shared one.

## 4. Shopping list

The kiosk's shopping list is an HA to-do list ([ADR 0003](decisions/0003-lists.md)).

1. **Settings → Devices & services → Add integration → Shopping List.** This creates `todo.shopping_list`.
2. Copy over what's on the current list (today a document in Kathleen's Claude project) once, using HA's **To-do lists** page or the kiosk.
3. Using a Google Tasks list instead works too (Google Tasks integration, same OAuth client); set `SHOPPING_LIST_ENTITY` in `.env` to its entity.

The HA phone app, Assist voice and (later) a Discord bot with its own HA token all see the same list.

## 5. Weather

Onboarding adds the **Met.no** integration for your home location, which creates `weather.forecast_home`. Either set `HA_WEATHER_ENTITY=weather.forecast_home` in `.env`, or rename the entity to `weather.home`. Any weather integration with daily forecasts works.

## 6. The `hub-service` user and token

Family Hub logs in to HA as its own limited user, never as you.

1. **Settings → People → Users → Add user** (turn on **Advanced mode** in your profile if the Users tab is hidden). Name it `hub-service`. Do **not** make it an administrator, and turn on **Can only log in from the local network**.
2. Log in to HA as `hub-service` (a private browser window is easiest).
3. Profile (bottom left) → **Security** → **Long-lived access tokens → Create token**. Name it `family-hub` and copy it. HA shows it only once.
4. Put it in `.env` on the Mac mini, and nowhere else:

   ```sh
   HA_MODE=live
   HA_URL=http://192.168.20.11:8123
   HA_TOKEN=<the token>
   # only if your entity names differ:
   # HA_WEATHER_ENTITY=weather.forecast_home
   # KIOSK_FAMILY_CALENDAR=calendar.family
   # SHOPPING_LIST_ENTITY=todo.shopping_list
   ```

To revoke it, delete the token on the same Security page. Family Hub never logs the token or shows it in errors. `hub-service` needs no extra permissions: non-admin users can read calendars and call `calendar.create_event` and `todo.*`.

## 7. Network

- The Family Hub `web` container (OrbStack on the Mac mini) must reach `192.168.20.11:8123`. OrbStack containers reach the LAN by default. Use the VM's bridged address, not `localhost`.
- Family Hub connects only to `HA_URL`. No other outbound calls.
- Keep HA off the internet. Nothing in Family Hub needs remote access to HA.

## 8. Switch Family Hub to live and check it

```sh
docker compose up -d --build
curl -s http://localhost:8000/healthz
```

Expect `"ha": {"mode": "live", "ok": true, "detail": "API running."}`.

- `HA rejected the token (401)`: create a new token (step 6).
- `unreachable` or `timed out`: check the URL, the VM's fixed IP and the VLAN path.
- Agenda empty: check the entity IDs in step 3c and that the calendars are enabled.

The kiosk keeps working when HA is down: the agenda says the calendar is offline, the weather tile says weather is unavailable, and the shopping list says it's offline. Chores, points and notes live in Family Hub's own database and keep working.

Optional: `HA_TIMEOUT_SECONDS` (default 5) controls how long each HA request may take.
