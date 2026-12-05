# Going live: from the MacBook to the front door

The one runbook and checklist for taking Family Hub from "works on the MacBook in mock mode" to "running at home". It links to the detailed guides instead of repeating them: [ha-setup.md](ha-setup.md) (Home Assistant) and [remote-access.md](remote-access.md) (HTTPS, DNS, firewall, Teleport).

## 0. How to use this document

Work top to bottom. Tick the boxes in section 11 as you go.

Every section and step carries a marker:

| Marker | Meaning |
|---|---|
| ✅ | Exercised in this repo's automated tests (724 pass in `docker compose run --rm web pytest`) or run on the dev MacBook while writing this document. |
| ⚠️ | Written from the code or from documentation and **not yet tried on the real hardware**. Verify it, and fix this document if it is wrong. |

Nothing in this repo has run on the Mac mini or the touchscreen yet, neither of which has arrived. So almost everything below is ⚠️. A ✅ means "this exact thing worked on the MacBook", not "works at home". Third-party steps (macOS, OrbStack, Chromium, cage, systemd, launchd) are the usual documented behavior; check the current docs where versions matter.

Two warnings that are not ⚠️ because the code says so:

- **Never run `docker compose down -v`.** It deletes the `pgdata` volume (the whole database) and `caddy_data` (the certificates). Plain `docker compose down` is safe.
- **Dev PIN 1234.** Whenever the web container starts with `HA_MODE=mock`, every profile without a PIN gets the PIN `1234` (`scripts/entrypoint.sh`, `seed_profiles --dev-pins`). That is why production starts with `HA_MODE=live` from the first boot, and why every real PIN is set *before* the kiosk is enrolled. If you ever run mock mode on the Mac mini (the fallback in section 11), check afterwards that no profile still has 1234.

**Defaults I chose for Scott (change any of them):** production starts directly in live mode (HA and its token exist by then; mock-mode rehearsal belongs on the MacBook); FileVault versus automatic restart is left as your decision (section 3.2); the kiosk is enrolled with a USB keyboard, a password and an authenticator code (section 5, step 9).

## 1. What you need before you start

| Thing | Detail |
|---|---|
| Mac mini | Apple Silicon, macOS, wired to the Servers VLAN (20) at `192.168.20.10`. Also runs AdGuard Home natively (CLAUDE.md). |
| Home Assistant | UTM VM on the Mac mini at `http://192.168.20.11:8123` ([ha-setup.md](ha-setup.md) step 1). |
| Touchscreen computer | A small Linux computer (Raspberry Pi or mini PC) with a 1920x1080 touchscreen, on the IoT VLAN (40) at `192.168.40.10`. |
| Hub name | `hub.hladkygrant.com`, answered only by AdGuard (no public record). |
| Accounts | Cloudflare (DNS and an API token), GoDaddy (registrar, nameservers), Google (calendars, through HA), UniFi admin, GitHub access to clone the repo. |
| Password manager | For `.env` secrets, the HA token, the Cloudflare token and the database passwords. |
| USB keyboard | For enrolling the kiosk (section 5, step 9, explains why). |
| Authenticator app | On Scott's phone, set up before the kiosk section: enrolling the kiosk needs a password plus a 6-digit code. |
| Fixed addresses | DHCP reservations (or static IPs) for the Mac mini, the HA VM and the kiosk computer. This document assumes `192.168.20.10`, `192.168.20.11` and `192.168.40.10` never change. |
| Network rules | CLAUDE.md: kids reach the app only on 443. [remote-access.md section 4](remote-access.md#4-firewall-who-reaches-port-443) lists the rules. |

## 2. Order of operations

Do the steps in this order. Each step ends with something you can check before going on.

| # | Step | Where | Check before moving on |
|---|---|---|---|
| 1 | Mac mini host setup | [section 3](#3-mac-mini-host-setup) | Mac mini restarts by itself after a power cut (or you have decided it should not, section 3.2) |
| 2 | Home Assistant VM, integrations and the `hub-service` token | [ha-setup.md](ha-setup.md) steps 1 to 6 | `http://192.168.20.11:8123` loads; token created for a **non-administrator** `hub-service` user |
| 3 | Hub on the Mac mini, live HA, HTTPS still off | [section 4](#4-install-and-configure-the-hub-in-production) steps 1 to 7 | `curl -s http://localhost:8000/healthz` shows `"status": "ok"` and `"mode": "live", "ok": true` |
| 4 | HTTPS and DNS. Only now turn on `COMPOSE_PROFILES=https` and `HUB_HTTPS=1` in `.env` (remote-access.md step 5 says when) | [remote-access.md](remote-access.md) steps 1 to 5 | `https://hub.hladkygrant.com/healthz` works from a laptop |
| 5 | Parent sign-in, authenticator app and passkeys | [section 4, step 8](#4-install-and-configure-the-hub-in-production) | Scott signs in with a passkey and has an authenticator app; Kathleen next |
| 6 | Family onboarding: **every PIN set**, chores, themes | steps below | Every person has a real PIN |
| 7 | Kiosk computer and enrollment | [section 5](#5-the-kiosk-computer) | Kiosk shows Home after a reboot |
| 8 | Backups | [section 7](#7-backups-and-restore) | A backup restored into a scratch database |
| 9 | Acceptance test | [section 6](#6-touch-acceptance-test-on-the-real-screen) and [section 11](#11-final-acceptance-checklist) | All boxes ticked |

**Family onboarding (step 6)** ⚠️. Do this from Scott's phone or laptop after step 5, **before the kiosk is enrolled**. In live mode profiles are created with no PIN, so nobody has a way into their own view yet:

1. Sign in at `https://hub.hladkygrant.com/account/login`, open **Parent tools**, **People & PINs** (`/parent/people`). Set a PIN for every person. The page says the admin parent can set anyone's PIN (`hub/parents/templates/parents/people.html`).
2. In the same page, set birthdays and turn the greeting on for whoever wants it (opt-in, off by default). Nothing but first names appears on the kiosk.
3. **Chores:** in live mode the entrypoint does not seed sample chores (mock mode seeds six if none exist). Add the real chores under **Chores**.
4. **Themes:** the kiosk picks a theme by season and holiday on its own. Under **Themes**, add family events (first day of school, Camp Quest week) and try the 30-second preview. Kids pick their own from "My theme" on their view; a parent can lock a kid onto the house theme.
5. Check the **Activity** page shows your changes (the audit log).

## 3. Mac mini host setup

Why it matters: the hub's containers only run while OrbStack runs, and OrbStack is a per-user app. If the Mac mini restarts after a power cut and nobody logs in, nothing starts.

### 3.1 Stay awake and restart after power loss ⚠️

Mac mini settings (check the current macOS docs; menu names move between versions):

- **System Settings, Energy** (older macOS: Energy Saver): turn on **Start up automatically after a power failure** and **Prevent automatic sleeping when the display is off** (and **Wake for network access**).
- The same from Terminal, which also lets you check the result:

```sh
sudo pmset -a autorestart 1   # start up after a power failure
sudo pmset -a sleep 0         # never system-sleep
sudo pmset -a displaysleep 0  # headless: nothing to blank
pmset -g                      # review the active settings
```

Test it for real by unplugging the power while the hub is running, then plugging it back in. The Mac mini should boot, log in and bring the hub back without you touching it (see 3.2).

### 3.2 Auto-login and FileVault: Scott decides ⚠️

The hub's autostart chain needs a logged-in user: OrbStack (and UTM, for Home Assistant) start at login.

| Choice | After a power cut | Cost |
|---|---|---|
| FileVault **off**, automatic login on (System Settings, Users & Groups, "Automatically log in as") | Mac boots, logs in, starts OrbStack and UTM, hub comes back with nobody home | Anyone with physical access to the Mac mini can read the disk and sees the logged-in desktop. The database holds PIN hashes, the audit log and `.env` (HA token, Cloudflare token). |
| FileVault **on** | The Mac stops at the FileVault password screen at boot. **The hub, Home Assistant and AdGuard (DNS for the whole house) stay down until someone types the password.** | Strong protection against theft of the disk. Automatic login is not available while FileVault is on. |

There is no setting that gives both. **Decide this before go-live.** This is Scott's call; the document does not decide it. If the Mac mini sits in a locked, central place and the main risk is a power cut while the family is away, auto-login is the practical choice. Whichever you choose, write it down in your password manager notes so the recovery step is known.

Decide the same way about **macOS automatic updates**: an update can restart the Mac mini at a time you did not pick, and with FileVault on that restart stops at the password screen. Either schedule updates by hand when someone is home, or accept the risk with auto-login. Also see 7.3: scheduled backups only run while a user is logged in.

### 3.3 OrbStack start at login ⚠️

1. Install [OrbStack](https://orbstack.dev/) and open it once.
2. In OrbStack's settings, turn on the option to start at login (the label has varied between versions; check its current docs).
3. Check it from a terminal after a reboot: `docker info` should answer without you opening OrbStack.

Containers come back on their own because `docker-compose.yml` sets `restart: unless-stopped` on `db`, `web` and `caddy`. ("Unless stopped" means: if you ran `docker compose stop`, they stay stopped after a reboot. Use `docker compose up -d` to start them again.)

### 3.4 Home Assistant VM starts at boot ⚠️

[ha-setup.md step 1.7](ha-setup.md#1-install-home-assistant-os-on-the-mac-mini): set the UTM VM to start when UTM launches, and add UTM to macOS Login Items. Verify by rebooting and checking `http://192.168.20.11:8123` loads without opening UTM. (The VM must come up before the hub can use live mode, but the hub copes with HA being down: section 9.)

AdGuard Home also runs natively on the Mac mini. Confirm it starts at boot too, because the kiosk and everyone else resolve `hub.hladkygrant.com` through it. Out of scope for this repo.

## 4. Install and configure the hub in production

⚠️ unless marked ✅. The compose file, entrypoint and settings were read for this section; the production path itself has not been run.

1. **Clone** on the Mac mini (any directory you will keep; the backup script and launchd job refer to it):

   ```sh
   git clone https://github.com/drauthlin/familyhub.git ~/familyhub
   cd ~/familyhub
   ```

   Use the repo's real remote if it differs.

2. **Create `.env`** (gitignored; start from the example):

   ```sh
   cp .env.example .env
   chmod 600 .env
   ```

3. **Generate secrets.** Passwords inside database URLs are URL-decoded by the app, so use hex (no characters that need escaping), and avoid `$` anywhere in `.env` (compose treats it as a variable):

   ```sh
   openssl rand -hex 24    # run once for each: owner password, app password
   python3 -c "import secrets; print(secrets.token_urlsafe(50))"   # DJANGO_SECRET_KEY, from .env.example
   ```

   If `python3` is missing, `openssl rand -hex 40` works for the secret key too.

4. **Set these in `.env`.** `.env.example` already contains uncommented lines for `DJANGO_DEBUG`, `HUB_HOSTNAME`, `POSTGRES_PASSWORD` and `HA_MODE`, so **edit those existing lines; do not append duplicates** (a duplicate silently overrides, depending on order). After editing, check:

   ```sh
   grep -E '^(DJANGO_DEBUG|HUB_HOSTNAME|POSTGRES_PASSWORD|HA_MODE)=' .env     # each should appear exactly once
   ```

   What the code enforces and what it does not: `DJANGO_SECRET_KEY` is enforced (with `DJANGO_DEBUG=0` the app refuses to start without it: `config/settings.py` raises `ImproperlyConfigured`). The others have unsafe defaults that the app will happily run with: `DJANGO_DEBUG` defaults to **1** in `docker-compose.yml` (debug mode, and kiosk enrollment is not required), `HUB_HOSTNAME` defaults to `localhost` (passkeys then bind to the wrong name and break), and `POSTGRES_PASSWORD` defaults to `hub`.

   ```sh
   # Required in practice
   DJANGO_DEBUG=0
   DJANGO_SECRET_KEY=<generated>
   HUB_HOSTNAME=hub.hladkygrant.com
   POSTGRES_PASSWORD=<owner password>

   # Home Assistant: live from the first start (HA and its token exist by now, section 2 step 2)
   HA_MODE=live
   HA_URL=http://192.168.20.11:8123
   HA_TOKEN=<token of the non-administrator hub-service user>

   # Keep port 8000 off the LAN
   WEB_BIND=127.0.0.1

   # Two database roles (below)
   MIGRATE_DATABASE_URL=postgres://hub:<owner password>@db:5432/hub
   DATABASE_URL=postgres://hub_app:<app password>@db:5432/hub

   # HTTPS: leave these commented out until order step 4 (remote-access.md step 5), then uncomment
   # turn on in order step 4 (remote-access.md step 5):
   # COMPOSE_PROFILES=https
   # HUB_HTTPS=1
   # ACME_EMAIL=<your email>
   # CADDY_DNS_PROVIDER=cloudflare
   # CADDY_DNS_TOKEN=<Cloudflare token limited to Zone > DNS > Edit>
   ```

   `hub-service` must be a non-administrator HA user ([ha-setup.md step 6](ha-setup.md#6-the-hub-service-user-and-token)): its long-lived token carries that user's full rights, so an admin token would hand the hub, and anyone who gets into the container, control of all of HA.

   Notes from the code:
   - `DJANGO_ALLOWED_HOSTS`: the hub hostname is added automatically. Keep `localhost,127.0.0.1` (the default) because the container's own healthcheck calls `http://127.0.0.1:8000/healthz`.
   - `TIME_ZONE` defaults to `America/New_York`. Leave it unless it is wrong.
   - `KIOSK_REQUIRE_DEVICE` defaults to on when `DJANGO_DEBUG=0`. Do not turn it off.
   - `HUB_HTTPS=1` makes session and CSRF cookies Secure and sets HSTS for one year on `hub.hladkygrant.com`. That is why it stays commented out until the certificate works (step 5 of [remote-access.md](remote-access.md#5-start-it)): with it on, you cannot sign in over plain HTTP.
   - `POSTGRES_PASSWORD` is only read when the `pgdata` volume is first created. Changing it later does not change the database password (use `ALTER ROLE`, remote-access.md section 8). Set it before the first start.

5. **How the two database roles work** (read from `scripts/entrypoint.sh` and `hub/core/management/commands/ensure_app_db_role.py`). When `MIGRATE_DATABASE_URL` is set, each time the web container starts it:
   1. runs `migrate` as the owner (`hub`, from `MIGRATE_DATABASE_URL`);
   2. runs `ensure_app_db_role` as the owner, which creates the login role named in `DATABASE_URL` (`hub_app`) if missing, sets its password, and grants it `SELECT, INSERT, UPDATE, DELETE` on all tables and `USAGE, SELECT` on all sequences in `public`, plus default privileges so future tables get the same;
   3. then runs the app as `hub_app`, which owns nothing. So it cannot drop or disable the append-only triggers on `audit_auditlog` and `chores_pointstransaction`, alter tables or create new ones.

   The app role's password lives only in `.env`. If `MIGRATE_DATABASE_URL` is empty, everything runs as the single owner role and none of this applies. ✅ `ensure_app_db_role` was run against a scratch database while writing this document: `hub_app` could read the audit log, got "must be owner of relation" when dropping the trigger, and got "audit_auditlog is append-only (UPDATE blocked)" on an update. Using the owner/app split with the real passwords is ⚠️.

   **Be honest about what the split protects.** `env_file: .env` passes every `.env` value into the web container, including `MIGRATE_DATABASE_URL` (the owner password) and `CADDY_DNS_TOKEN`. So the `hub_app` role limits SQL mistakes and a compromised web session, not code that runs inside the app container, which can read the owner URL from its environment. (Open improvement: run migrations from a one-shot service so the running app never holds the owner password; see section 13.)

6. **Start it.** Before the first start with HTTPS on (order step 4), make sure ports 80 and 443 are free on the Mac mini. AdGuard Home's web UI or DNS-over-HTTPS may be holding them. Both commands must print nothing:

   ```sh
   sudo lsof -nP -iTCP:443 -sTCP:LISTEN
   sudo lsof -nP -iTCP:80 -sTCP:LISTEN
   ```

   If AdGuard holds one, move AdGuard's UI to another port before enabling Caddy. Then:


   ```sh
   docker compose up -d --build
   docker compose ps
   docker compose logs -f web      # Ctrl-C when you see uvicorn running
   ```

   The first build also builds the Caddy image with the Cloudflare plugin and needs internet. ✅ `docker compose up -d --build` in dev mode (no `.env`, no https profile) works on the MacBook; the https profile and the two-role start have not run.

7. **Health checks.**

   ```sh
   curl -s http://localhost:8000/healthz                  # on the Mac mini (port 8000 is bound to 127.0.0.1)
   curl -s https://hub.hladkygrant.com/healthz            # from any computer once order step 4 (DNS and certificate) is done
   docker compose ps                                      # web and db should say (healthy)
   docker compose logs --tail=100 web
   docker compose logs --tail=100 caddy
   ```

   Expect `"mode": "live", "ok": true` in the `ha` part. ✅ In mock mode on the MacBook `/healthz` returns `{"status": "ok", "db": true, "ha": {"mode": "mock", "ok": true, ...}, "live": {...}}`; the live shape is ⚠️. It returns HTTP 503 only if the database is down; HA being down does not make it unhealthy.

8. **Parent sign-in** (ADR 0005). On the Mac mini:

   ```sh
   docker compose exec web python manage.py parent_login scott
   docker compose exec web python manage.py parent_login kathleen
   ```

   Each asks for a password of at least 12 characters (never shown or logged), and marks Scott (the `is_admin` profile) as staff and superuser. Kathleen is **not** staff: she can use Parent tools but cannot enroll a screen or use `/admin/`. Then sign in at `/account/login`, open **Sign-in methods** and add a passkey (needs HTTPS on the real hostname). **Also add an authenticator app for Scott now**, not later: enrolling the kiosk (section 5, step 9) needs the password plus a 6-digit code, because a passkey on the kiosk computer is unlikely to work. Parent tools only open after one of the two is set up.

   **You do not need `createsuperuser`.** README used to say so, but kiosk enrollment and the Django admin both require a staff user *with a second factor* (`hub/accounts/access.py`: `verified_staff_required`; `hub/kiosk/access.py`), and a bare superuser has none.

9. **Set every PIN** (section 2, family onboarding). Do it before enrolling the kiosk.

10. **Enroll the kiosk** is in section 5, step 9 (it needs the kiosk running).

## 5. The kiosk computer

⚠️ All of this is written from documentation and **untested here**. It assumes a Debian-based Linux (Raspberry Pi OS Bookworm or Debian/Ubuntu on a mini PC) with `systemd`, `chromium` and `cage` (a small Wayland compositor built to run one fullscreen app) from the distro packages. Package and binary names differ (`chromium` vs `chromium-browser`); adjust. On Raspberry Pi OS the default desktop and its display manager would also compete for the screen: use the Lite image. On an image with a desktop, disable its display manager (for example `sudo systemctl disable lightdm`, or whichever it uses) and keep `multi-user.target` as the default target, so cage owns the display.

If you would rather use X11, the equivalent is: auto-login to a minimal X session that runs `unclutter`, `xset` and Chromium from its autostart. The cage approach is shown because it is one small unit file and has no desktop to leave open.

0. **Updates.** Kiosk OS unattended upgrades can change Chromium's behavior (flags that worked can stop working). Update on purpose, with someone at the screen, not by surprise: turn off automatic upgrades for `chromium` or the whole system and re-run section 6 after each update.

1. **Install** (adjust package names):

   ```sh
   sudo apt update
   sudo apt install --no-install-recommends cage chromium curl
   ```

2. **A dedicated user** with no password login (the service runs as it):

   ```sh
   sudo adduser --disabled-password --gecos "" kiosk
   sudo usermod -aG video,input,render kiosk
   ```

3. **The launch script**, `/usr/local/bin/hub-kiosk.sh` (waits for the hub before starting Chromium; see "Boot before the network" below):

   ```sh
   #!/bin/sh
   URL=https://hub.hladkygrant.com/
   until curl -fsS -o /dev/null --max-time 5 "${URL}healthz"; do
     sleep 5
   done
   exec chromium \
     --kiosk \
     --noerrdialogs \
     --disable-infobars \
     --no-first-run \
     --disable-session-crashed-bubble \
     --hide-crash-restore-bubble \
     --ozone-platform=wayland \
     --overscroll-history-navigation=0 \
     --disable-pinch \
     --touch-events=enabled \
     --password-store=basic \
     --user-data-dir=/home/kiosk/chromium-profile \
     "$URL"
   ```

   ```sh
   sudo chmod +x /usr/local/bin/hub-kiosk.sh
   ```

   What the flags do:

   | Flag | Effect |
   |---|---|
   | `--kiosk` | Fullscreen with no address bar or tabs. |
   | `--noerrdialogs` | Suppresses Chromium's own error dialogs. |
   | `--disable-infobars` | A long-standing flag that current Chromium likely ignores. Harmless; drop it if you prefer. |
   | `--no-first-run` | Skips the first-run welcome and default-browser prompt. |
   | `--disable-session-crashed-bubble` and `--hide-crash-restore-bubble` | Both aim at the "Restore pages?" bubble after a crash or power cut. The first is probably ignored by current Chromium and the second is the newer flag; I am unsure which one your version honors, so both are listed. Test by killing Chromium (`pkill chromium`) or pulling the power. |
   | `--ozone-platform=wayland` | Runs Chromium as a native Wayland client, which cage needs. Whether the flag is required or `--ozone-platform-hint=auto` is enough depends on the Chromium version. |
   | `--overscroll-history-navigation=0` | A sideways swipe at the edge of a page does not trigger browser back/forward. Matters here because the hub is itself swipeable. |
   | `--disable-pinch` | Two-finger pinch does not zoom the page. |
   | `--touch-events=enabled` | Forces touch events on. It is the default when a touchscreen is detected; it is here as a safety net. |
   | `--password-store=basic` | Avoids a keyring prompt on a desktop-less system. |
   | `--user-data-dir=...` | Keeps the profile (including the enrollment cookie) in a known place. **Never delete this directory** unless you mean to un-enroll the screen. |

   Chromium's flags change between versions; run `chromium --version` and check the current list if one does nothing. Remember the 1920x1080 target: set the output mode in your compositor or the OS if the panel is not at that resolution.

4. **The service**, `/etc/systemd/system/hub-kiosk.service`. This follows the pattern in cage's own documentation (a login-session service on a free virtual terminal); check the current cage docs if it does not start:

   ```ini
   [Unit]
   Description=Family Hub kiosk (cage + Chromium)
   After=systemd-user-sessions.service network-online.target plymouth-quit-wait.service
   Wants=network-online.target
   Conflicts=getty@tty7.service
   After=getty@tty7.service

   [Service]
   User=kiosk
   PAMName=login
   TTYPath=/dev/tty7
   StandardInput=tty
   StandardOutput=journal
   StandardError=journal
   UtmpIdentifier=tty7
   UtmpMode=user
   ExecStart=/usr/bin/cage -- /usr/local/bin/hub-kiosk.sh
   Restart=always
   RestartSec=5

   [Install]
   WantedBy=multi-user.target
   ```

   ```sh
   sudo systemctl daemon-reload
   sudo systemctl enable --now hub-kiosk.service
   journalctl -u hub-kiosk.service -f
   ```

   This unit is unverified. It relies on `PAMName=login` (and `pam_systemd`) to create the user's runtime directory, and I do not know whether cage needs its own PAM file on your distro; if cage cannot find `XDG_RUNTIME_DIR`, start there. `Restart=always` is what restarts Chromium if it crashes: when Chromium exits, cage exits, systemd starts it again after 5 seconds. This gives "auto-login" in effect: the `kiosk` user's session is started by the service, not by a login screen.

5. **Hide the mouse cursor.** With only a touchscreen attached there is normally no visible pointer, but I could not confirm exactly how cage treats the cursor, so check on the real screen. If a cursor shows (a USB mouse is plugged in, for example), unplug the mouse for normal running. On X11 the usual tool is `unclutter -idle 0 -root`.

6. **Keep the display on.** The app dims itself at night: night mode is a dark overlay drawn inside the page (`static/js/night.js`, 21:00 to 06:00 by default, a touch wakes it). It does not switch the physical panel off, and it needs the panel powered and awake, otherwise a dark screen would not respond to the first touch the way the app expects. So stop the OS from blanking or sleeping the display:
   - Console blanking: add `consoleblank=0` to the kernel command line (on Raspberry Pi OS, `/boot/firmware/cmdline.txt`, one line; check the current docs).
   - On X11: `xset s off; xset -dpms; xset s noblank`.
   - Under cage I could not confirm whether any blanking or idle timeout applies. Leave the screen untouched for an hour and see. Also turn off any "screen off after idle" setting in the panel's own on-screen menu.
   - Do not power the panel off at night to save energy or avoid burn-in without a plan to wake it; the app's night mode assumes it is on.

7. **Time sync.** The app decides night mode from the **browser's clock** (the page gets the server's time zone as `data-tz`, but the time comes from the kiosk), and TLS needs a sane clock. Make sure time sync is on and check it:

   ```sh
   timedatectl status     # "System clock synchronized: yes"
   ```

   `systemd-timesyncd` or `chrony` are the usual choices. A Raspberry Pi has no battery-backed clock, so after a power cut it starts with a wrong time until NTP answers. The IoT VLAN needs outbound NTP (or a local NTP server) and DNS to AdGuard (`192.168.20.10`); check the UniFi rules allow that.

8. **Network and firewall.** The kiosk at `192.168.40.10` must reach the Mac mini on **TCP 443** and use AdGuard for DNS so `hub.hladkygrant.com` resolves. **remote-access.md does not cover two rules the kiosk also needs:** IoT VLAN to AdGuard (`192.168.20.10`) on port 53, UDP and TCP, and outbound NTP (or a local NTP server). Add them in UniFi and tick them in section 11. The 443 rule is in [remote-access.md section 4](remote-access.md#4-firewall-who-reaches-port-443) and CLAUDE.md. Test from the kiosk:

   ```sh
   getent hosts hub.hladkygrant.com        # should print the Mac mini's address
   curl -sS https://hub.hladkygrant.com/healthz
   ```

9. **Enroll the screen** (ADR 0002). Before enrollment the kiosk shows a 403 page, "This screen isn't set up yet". With a USB keyboard on the kiosk (the app has no on-screen keyboard, and the password is at least 12 characters):
   Kathleen's account is not staff, so only Scott can do this (it also means only Scott can open `/admin/`).
   1. Open the sign-in page. In kiosk mode there is no address bar, so click the "Parent: set up this screen" link on that 403 page (it points to `/kiosk/enroll`), which redirects to `/account/login`.
   2. Sign in as Scott with the password plus the 6-digit code from his authenticator app (set up in section 4, step 8). A passkey on the kiosk computer is unlikely to work, so do not plan on one. Open improvement: a one-time enrollment code or an on-screen keyboard would remove the need for a USB keyboard (section 13); neither exists today.
   3. Open the enrollment page, name it "Front door", submit. The app sets the `fh_kiosk` cookie (HttpOnly, 5 years, Secure when the request is HTTPS) and goes to the family view.
   4. **Sign out** of the parent account on the kiosk (the cookie is what keeps the screen enrolled). While a verified staff session is signed in there, anyone at the front door has Parent tools until the 30-minute idle timeout (`ACCOUNT_IDLE_MINUTES`) ends it.

   The enrollment cookie lives in the Chromium profile under `--user-data-dir`. If that profile is wiped, or the cookie was set over HTTP and you moved to HTTPS, enroll again, and revoke the old entry under **Parent tools, Screens**.

10. **If the kiosk boots before the network (or before the hub).** After a power cut the kiosk will usually come up before the Mac mini has logged in and restarted its containers. The launch script above loops on `/healthz` until the hub answers, then starts Chromium, so it never sits on Chromium's "can't reach this site" page. Two limits to know about, both ⚠️ to test (section 6, item 12): the hub going down *while* Chromium is open depends on the page's own retry behavior (each panel shows "Couldn't load this page" with a retry button, live updates reconnect, timers keep polling); and a full-page error in Chromium would need a reload. If that happens in practice, add a small watchdog that restarts the service when `/healthz` has failed for several minutes.

## 6. Touch acceptance test on the real screen

⚠️ **This is the biggest open item.** Swipe between pages has only ever been tried with a mouse and scripted scrolling. The pager is CSS scroll-snap plus a little JavaScript (`static/js/pager.js`), which should behave on touch, but nobody has put a finger on it. Do this standing at the screen, in the real room light.

Use a parent profile and a kid profile. Expected values come from the code.

| # | Check | Expected |
|---|---|---|
| 1 | Swipe left/right between **Home, Week, Shopping, Notes** | Pages snap into place; the active tab highlights; the URL hash changes (`#week`, ...). |
| 2 | Swipe at the very edge of the screen, and swipe fast | Pages change, the browser does not go "back", nothing scrolls the whole page up or down. |
| 3 | Tap each tab in the tab bar | The pager slides to that page. |
| 4 | Tap targets: buttons, tabs, profile avatars, PIN keys | Easy to hit with a finger at arm's length; none feel smaller than about 56px (the design rule in CLAUDE.md). Note any that miss. |
| 5 | Pinch with two fingers | Nothing zooms (`--disable-pinch`). |
| 6 | PIN pad: tap a profile, enter its PIN | Correct PIN opens that person's view. A wrong PIN says so. Five wrong PINs show "Too many tries. Try again in N minutes". |
| 7 | Kid idle timeout | A kid view returns to the family view after 2 minutes with no touch (`KIOSK_KID_IDLE_SECONDS`, 120). |
| 8 | Parent idle timeout | A parent view (and Parent tools) returns to the family view after 5 minutes (`KIOSK_PARENT_IDLE_SECONDS`, 300). |
| 9 | Pager returns to Home | Swipe to Week or Notes, leave it 5 minutes (fixed in code, `PAGER_IDLE_SECONDS`); it slides back to Home, and Week goes back to the current week. |
| 10 | Night mode | After 21:00 the screen dims with the overlay. The first touch only wakes it (it does not press whatever is underneath), stays bright for 60 seconds after the last touch (`KIOSK_WAKE_SECONDS`), then dims again. To test it in the daytime, set `KIOSK_NIGHT_START` to a time a few minutes ahead in `.env`, `docker compose up -d`, reload the kiosk page (or restart the kiosk service) so it picks up the new value, and put it back after (and reload again). |
| 11 | Theme change reaches the screen | A parent preview (Parent tools, Themes) shows for 30 seconds and the page reloads back by itself. A manual override or a new event reaches the kiosk within about 10 minutes (the kiosk polls `/kiosk/theme` every 10 minutes; it never reloads at night, while a PIN pad is open or while a field has focus). Reload by hand to see it sooner. |
| 12 | Hub restart while the kiosk is open | `docker compose restart web` on the Mac mini. Panels may show "Couldn't load this page" with a "Try again" button for a moment; the screen should recover without anyone touching the kiosk computer. Note exactly what you see. |
| 13 | Birthday greeting | Set a parent or kid's birthday to today and the greeting on (Parent tools, People, Birthday). The family view switches to the Birthday theme and says "Happy birthday" with the first name only. Put it back afterwards. |
| 14 | HA offline (once live) | Stop the HA VM. Agenda says "Calendar is offline", weather says "Weather unavailable", shopping says it is offline; chores, points and notes keep working. Start it again and confirm they come back. |

**If the screen sends mouse events instead of touch.** Some panels or drivers present a touchscreen as a mouse. Symptoms: taps work but swiping does not, or swipes select text. The tabs and the left/right arrow keys still work (`pager.js`), so the screen is usable, but swiping is the main way to move around. To check, open `chrome://version` in a regular (non-kiosk) Chromium on the same machine to confirm the command line, and open DevTools in a test page and log `pointerType` (a touchscreen reports `touch`, a mouse reports `mouse`):

```js
document.addEventListener('pointerdown', e => console.log(e.pointerType));
```

You can also run `libinput list-devices` (package `libinput-tools`) to see whether the panel is listed with the touch capability. If it really reports `mouse`, check the panel's USB mode or driver before changing anything in the app.

## 7. Backups and restore

✅ for the script and the restore into a scratch database (tested on the MacBook against the dev stack, see below); ⚠️ for restoring over the live database, scheduling and copying off the machine.

### 7.1 What to back up, and why

| What | Where it lives | Backup |
|---|---|---|
| Profiles, PIN hashes, kiosk device tokens (hashed), chores, points ledger, audit log, notes, themes, family events, parent sign-ins (passkeys, TOTP) | Postgres (`pgdata` volume) | `scripts/backup-db.sh` (this section) |
| The shopping list, calendar config, HA settings | Home Assistant | HA's own backups ([ha-setup.md step 2](ha-setup.md#2-onboarding-first-login), Settings, System, Backups). Download a copy off the machine now and then. |
| `.env` secrets (`DJANGO_SECRET_KEY`, database passwords, `HA_TOKEN`, `CADDY_DNS_TOKEN`) | The Mac mini only | Keep them in a password manager. The database dump does **not** contain them. |
| Caddy certificates (`caddy_data` volume) | Docker volume | Do not bother: Caddy re-issues them. Do not delete the volume repeatedly (Let's Encrypt has rate limits). |
| The code | Git | Already in the repo. |

The dump is more sensitive than it looks. It holds the PIN hashes, the parents' **password hashes**, their **TOTP secret keys** (enough to generate valid sign-in codes), Django **session rows** and the audit log. It is not encrypted. Treat the backup folder like a password vault: the script makes it mode 700 and files mode 600, but a copy that leaves the machine needs its own protection (7.4).

### 7.2 Run a backup ✅

```sh
cd ~/familyhub
scripts/backup-db.sh
```

`scripts/backup-db.sh` (POSIX sh, `set -eu`) can run from any directory: it changes to the repo root itself. It runs `pg_dump -Fc` inside the `db` container as the compose database user and database (`POSTGRES_USER` / `POSTGRES_DB`; `.env` overrides the compose defaults `hub` / `hub` because it reads them from the container's own environment). No password is read, passed or printed; the dump uses the container's local socket.

It writes `family-hub-YYYYmmdd-HHMMSS.dump` into `BACKUP_DIR` (an absolute path; default `$HOME/family-hub-backups`, created mode 700; a relative path is rejected, and if the parent directory does not exist, for example an unmounted `/Volumes/Backup`, it exits 1 instead of creating it on the internal disk), writes to a `.partial` file first, then checks the dump is non-empty and readable with `pg_restore --list` before renaming it. On any failure it removes the partial file and exits non-zero. It then keeps the newest `KEEP` backups (default 14) and deletes older files. Retention only touches files named exactly `family-hub-YYYYmmdd-HHMMSS.dump`; a renamed file such as `family-hub-20261203-010101-pre-upgrade.dump` is left alone. To keep one backup permanently, copy it to another folder or rename it.

```sh
BACKUP_DIR=/Volumes/Backup/family-hub KEEP=30 scripts/backup-db.sh
```

Example output:

```text
backup: dumping database to /Users/you/family-hub-backups/family-hub-20261205-175207.dump
backup: ok, 84352 bytes, verified readable with pg_restore --list
backup: done (keeping the newest 14 in /Users/you/family-hub-backups)
```

Exit codes: 0 success, 1 failure (db not running, empty or unreadable dump, backup disk missing), 2 bad settings (`KEEP` not a whole number of 1 or more, or has a leading zero; `BACKUP_DIR` not absolute). `*.dump` is in `.gitignore`.

### 7.3 Schedule it with launchd ⚠️

The script is tested; this schedule is not. A LaunchAgent (the `gui` domain below) only runs while that user is logged in. With FileVault on and nobody logged in after a power cut, **backups silently stop** until someone logs in. Example for a daily run at 03:15, as a LaunchAgent for the user that runs OrbStack. Save as `~/Library/LaunchAgents/com.hladkygrant.familyhub-backup.plist` and replace `USER`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.hladkygrant.familyhub-backup</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/sh</string>
    <string>/Users/USER/familyhub/scripts/backup-db.sh</string>
  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key>
    <string>/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin</string>
  </dict>
  <key>StartCalendarInterval</key>
  <dict>
    <key>Hour</key><integer>3</integer>
    <key>Minute</key><integer>15</integer>
  </dict>
  <key>StandardOutPath</key>
  <string>/Users/USER/family-hub-backups/backup.log</string>
  <key>StandardErrorPath</key>
  <string>/Users/USER/family-hub-backups/backup.log</string>
</dict>
</plist>
```

```sh
mkdir -m 700 -p ~/family-hub-backups
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.hladkygrant.familyhub-backup.plist
launchctl kickstart gui/$(id -u)/com.hladkygrant.familyhub-backup   # run it once now
tail ~/family-hub-backups/backup.log
```

launchd gives jobs a minimal `PATH`. Run `command -v docker` in Terminal and make sure that directory is in the `PATH` above (OrbStack normally links `docker` into one of these; check). The log file lives in the backup folder, so it is not matched by the retention pattern. Nothing alerts you when a backup fails: look at `backup.log` and the newest file's date when you do your weekly check (section 9).

### 7.4 Copy backups off the machine ⚠️

A backup on the same Mac mini only protects against a bad update, not a dead disk, fire or theft. Options (none is assumed; pick one):

- Time Machine to an external disk: it backs up the home folder, which includes `~/family-hub-backups`, unless you excluded it. The copy is only encrypted if "Encrypt backups" was chosen for that disk.
- `rsync` or `scp` to another computer or a NAS on the network, run after the backup (a second launchd job, or a line in a wrapper script).
- A cloud sync folder or a cloud storage upload tool. The dump is unencrypted (see 7.1), so encrypt it first if it leaves the house; `age`, `gpg` and Time Machine's disk encryption are all options, and this document does not choose one.
- A USB stick rotated by hand.

Whatever you pick, test it by restoring from the copy, not from the original.

<a id="restore"></a>

### 7.5 Restore (✅ pg_restore into a scratch database; ⚠️ the drop-and-recreate on the live database and the app role coming back on `docker compose up -d web`)

What was tested on the MacBook against the dev stack (details in 7.6): the full sequence below (drop, create, restore with `--no-acl`, then the entrypoint's `migrate` and `ensure_app_db_role`) was run against a scratch database named `hub_restore_test`, never against the live `hub` database, and the app role came back with its grants. Earlier: a dump taken with the script was restored into a freshly created scratch database with `pg_restore`; row counts for `profiles_profile`, `audit_auditlog`, `chores_chore`, `chores_pointstransaction` and `django_migrations` matched the live database; both append-only triggers were present in the restored copy and an `UPDATE` on `audit_auditlog` was refused.

Facts the tests showed, in the order you need them:

- **A restore onto a database that already has the schema errors out.** Plain `pg_restore` onto the existing tables ended with `errors ignored on restore: 162` and exit code 1. So restore into an empty database: drop and recreate it first (the sequence below). `pg_restore --clean --if-exists` also worked on a scratch database (exit 0, same row counts), but it only removes objects that are in the dump, so drop-and-recreate is the cleaner choice.
- **The database roles are not in the dump.** `pg_dump` saves the grants (ACLs) but not the roles. Restoring a dump that contains grants to `hub_app` when `hub_app` does not exist prints `role "hub_app" does not exist` errors (51 of them in the test, and the data was still restored). Use `--no-acl`: that skips the grants, and `ensure_app_db_role` recreates the role and all of them when the web container starts. ✅ tested: restored with `--no-acl` with no `hub_app` role present, exit 0; then `ensure_app_db_role` ran against it and `hub_app` was blocked from touching the triggers.
- **The append-only triggers come back with the dump.** `audit_auditlog_no_update_delete` and `chores_points_no_update_delete` (and their functions) are part of the schema and are restored as they were. You do not recreate them.
- Do not run `migrate` before restoring. The dump already contains the `django_migrations` table.

**This deletes the live database and replaces it with the file. For a test, use the scratch-database block below instead.** Replace the file name. `POSTGRES_USER` and `POSTGRES_DB` come from the db container's environment, the same way the backup script reads them. The dump file is streamed in from the host, so nothing needs copying into the container.

```sh
cd ~/familyhub
FILE=~/family-hub-backups/family-hub-20261205-031500.dump

# 0. Look at what you are restoring (lists tables, triggers etc.)
docker compose exec -T db pg_restore --list < "$FILE" | head -20

# 1. Stop the app so nothing is connected (the database stays up)
docker compose stop web

# 1b. Safety copy of the CURRENT data, before anything is dropped. Do not skip this.
scripts/backup-db.sh

# 2. Drop and recreate an empty database
docker compose exec -T db sh -c 'dropdb -U "$POSTGRES_USER" "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" "$POSTGRES_DB"'

# 3. Restore without the grants; stop at the first error
docker compose exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-acl --exit-on-error' < "$FILE"

# If step 3 fails, do NOT start web. Repeat steps 2 and 3 with the safety copy you just took in 1b.

# 4. Start the app: it runs migrate (a no-op or newer migrations) and ensure_app_db_role (recreates hub_app and its grants)
docker compose up -d web
docker compose logs --tail=30 web
curl -s http://localhost:8000/healthz
```

**If step 3 fails, do not start `web`.** Repeat the drop and restore (steps 2 and 3) with the safety copy you just took (the newest file in the backup folder), then start `web`.

If `dropdb` says the database is being accessed by other users, something is still connected: `docker compose stop web` first, and make sure no `psql` session is open.

**On a new machine** (fresh clone, fresh volumes): put your `.env` in place first (the same `POSTGRES_PASSWORD`, `DATABASE_URL`, `MIGRATE_DATABASE_URL`), then:

```sh
docker compose up -d db        # creates an empty database
# wait until: docker compose ps  shows db (healthy)
docker compose exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-acl --exit-on-error' < "$FILE"
docker compose up -d --build   # web (and caddy) start; ensure_app_db_role creates hub_app
```

If `web` started first and already created the schema, use the drop-and-recreate sequence above instead.

Afterwards: check Parent tools, **Activity**, still shows the old history; sign-ins (passkeys) are in the database and still work; the kiosk enrollment cookie still matches (the device tokens are in the database). Passkeys depend on the hostname, not the machine, so they survive a move as long as `HUB_HOSTNAME` is unchanged.

**Restore into a scratch database to prove a backup works** (does not touch the live data; do this occasionally):

```sh
docker compose exec -T db sh -c 'dropdb --if-exists -U "$POSTGRES_USER" hub_restore_test; createdb -U "$POSTGRES_USER" hub_restore_test'
docker compose exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d hub_restore_test --no-acl --exit-on-error' < "$FILE"
docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d hub_restore_test -Atc "select count(*) from audit_auditlog"'
docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "select count(*) from audit_auditlog"'
docker compose exec -T db sh -c 'dropdb -U "$POSTGRES_USER" hub_restore_test'
```

(The second count differs from the first if the live database has had writes since the backup.)

### 7.6 What this was tested with ✅

On the dev MacBook, dev stack (`docker compose up -d --build`, mock mode, Postgres 17), twice (first pass and a re-test after review fixes):

- Script run from the repo root and from `/`; retention with `KEEP=2` over several runs: the oldest exactly-named backups were deleted, and an unrelated `notmine.txt`, `family-hub-notes.dump`, `family-hub-20261203-010101-pre-upgrade.dump` and `family-hub-20261203-010101 copy.dump` in the same folder were left alone.
- `KEEP=00` and `KEEP=08` exit 2 and delete nothing; `KEEP=abc` exits 2; a relative `BACKUP_DIR` exits 2; a `BACKUP_DIR` whose parent does not exist exits 1 without creating anything; a run with the db container stopped exits 1 with no `.partial` or dump file left behind.
- Round trip: dump restored into a scratch database with `pg_restore --exit-on-error`; row counts for `profiles_profile`, `audit_auditlog`, `chores_chore`, `chores_pointstransaction` and `django_migrations` matched; both append-only triggers present and an `UPDATE` on `audit_auditlog` refused.
- Full sequence on a scratch database named `hub_restore_test` that already held the schema: `dropdb`, `createdb`, `pg_restore --no-acl --exit-on-error` (exit 0), then the container entrypoint's `migrate` + `ensure_app_db_role` + `seed_profiles` (run with `docker compose run --rm --no-deps web uvicorn --version` and the scratch database in `DATABASE_URL`/`MIGRATE_DATABASE_URL`): `hub_app` was created, could not drop the trigger ("must be owner of relation") and was refused an `UPDATE` on the audit log.
- Restore with and without `--no-acl`, with and without the `hub_app` role present.

Not tested: a run from launchd, a corrupted dump failing the `pg_restore --list` check, the sequence against the real `hub` database name (the commands are identical apart from the name, and read the name from the container environment), `shellcheck` (not installed on the MacBook), and anything on the Mac mini.

## 8. Updating the hub

⚠️ (the steps are standard compose usage; only the backup script is ✅).

```sh
cd ~/familyhub
scripts/backup-db.sh                    # 1. back up first
git pull --ff-only                      # 2. new code
docker compose up -d --build            # 3. rebuild and restart
docker compose ps                       # 4. check
docker compose logs --tail=50 web
curl -s https://hub.hladkygrant.com/healthz
```

**What happens on start.** The web container runs `migrate` (as the owner when `MIGRATE_DATABASE_URL` is set), then `ensure_app_db_role`, then `seed_profiles` (creates any missing household profiles; it never changes existing ones). New tables automatically get the grants for `hub_app`. The site is down for the length of the rebuild and the start, usually well under a minute once the image is built.

**Is it healthy?** `docker compose ps` shows `web` as `(healthy)`, `/healthz` says `"status": "ok"`, the kiosk is still showing Home, and `docker compose logs web` has no tracebacks. Look at `docker compose exec web python manage.py showmigrations` if you want to confirm which migrations are applied (`[X]`).

**Rolling back.**

1. If the new version did not run a migration (check the log, or `git log` for new files under `hub/*/migrations/`): `git checkout <previous commit>` and `docker compose up -d --build`.
2. If a migration ran: going back to old code with a newer schema may not work, and Django migrations are not reliably reversible. Check out the previous commit, then **restore the backup you took in step 1** with the drop-and-recreate sequence in [7.5](#restore), and `docker compose up -d --build`. Anything written between the backup and the rollback is lost, which is why you update when nobody is mid-chore.
3. Keep the known-good commit hash written down before you update (`git rev-parse --short HEAD`).

## 9. Day-to-day health

⚠️ read from the code; confirm each on the real screens.

- **HA outage.** The hub stays up (`/healthz` is still 200). The agenda and week view say the calendar is offline ("Calendar is offline. Showing nothing for now."), weather says "Weather unavailable", and the shopping list says it is offline (retry shortly). Chores, points, notes, PINs and themes live in Postgres and keep working. Adding a calendar event from the kiosk fails while HA is down. Look at `/healthz` (`ha.detail`) to see why, and ha-setup.md step 8 for the usual causes.
- **PIN lockout.** Five wrong PINs lock that profile for 5 minutes; the pad says "Too many tries. Try again in N minutes". A parent can clear it early under **Parent tools, People & PINs, Unlock** (audit-logged). Locked-out parent *sign-ins* (passwords) are separate: 5 wrong tries lock the account for 15 minutes; `manage.py parent_login <name>` resets the password and clears the lock.
- **Audit log.** Parent tools, **Activity** shows recent events. The full log is in the Django admin under Audit logs (`/admin/`, needs a signed-in parent with a second factor). It is append-only, enforced by the database.
- **Logs.**

  ```sh
  docker compose ps
  docker compose logs --tail=100 web
  docker compose logs --tail=100 caddy
  docker compose logs -f web            # follow; Ctrl-C to stop
  ```

- **Live-updates status.** `/healthz` reports the number of connected screens (`live.screens`) and the HA event stream state (`live.ha_events.state`: `off`, `connecting`, `connected` or `reconnecting`). The cap is `LIVE_MAX_CLIENTS` (20).
- **A weekly check** (two minutes): newest file in `~/family-hub-backups` is from the last day or two, `docker compose ps` is healthy, the HA backup list has a recent entry, and the kiosk is on the right theme.

## 10. Only tested on mock data

Everything the family sees was built and tested against the mock adapter (`HA_MODE=mock`) and against recorded-style HA responses written from the HA developer docs. The files in `tests/ha_responses/` follow the documented shapes and, per their own README, are to be replaced with responses captured from the real HA once it is connected. They are not captures from your HA.

| Area | What has been exercised | What to watch in the first week |
|---|---|---|
| Live HA adapter, reads (`hub/integrations/ha_live.py`: `/api/`, `/api/calendars`, calendar events, `/api/states/<weather>`, weather forecast service, `todo.get_items`) | Contract tests against hand-built JSON in `tests/ha_responses/` | Agenda and week match what Google Calendar shows, including all-day and overnight events and time zones. Set `LOG_LEVEL=DEBUG` temporarily if something is missing. Keep a sample of the real responses and put them in `tests/ha_responses/`. |
| Live HA adapter, writes (calendar event creation, `calendar.create_event`; to-do add/update, `todo.add_item`, `todo.update_item`) | Tests of the request bodies against a stub | Add an event from the kiosk as a kid: it should appear in Google Calendar on the Family calendar with a trailing `[Name]` tag, in the right time slot and the right all-day handling. Add, tick and untick a shopping item; check the HA to-do list agrees. |
| Weather entity names | Fixtures only. The default is `weather.home`; a fresh HA creates `weather.forecast_home` (ha-setup.md step 5) | If the tile says "Weather unavailable" while HA is fine, set `HA_WEATHER_ENTITY`. |
| Calendar entity names | `calendar.family`, `calendar.scott`, `calendar.kathleen` are assumed | If a person's events do not show, check the entity IDs and each profile's calendar entity in the admin. |
| Shopping list | Mock list and recorded `todo.get_items` | The same list should appear in the HA app. Rapid add/remove from two devices. |
| HA WebSocket event stream and live updates (`hub/live/ha_stream.py`, `/live/events`) | Tests with a fake stream; no real HA WebSocket | `/healthz` `live.ha_events.state` should settle on `connected`. Add a shopping item from the HA app: the kiosk should update within seconds; if it only updates after a minute or so, the stream is not delivering and the timers are doing the work (still correct, but slower). Restart HA and confirm the state goes `reconnecting`, then `connected` again. Note that calendar entities only change when an event starts or ends, so a new Google event may take up to the 60-second agenda timer. |
| Passkeys on the real hostname | Tests; `http://localhost:8000` in dev | Registration and sign-in on `https://hub.hladkygrant.com` from Scott's and Kathleen's phones and a laptop. Passkeys are bound to `HUB_HOSTNAME`; opening the hub by IP address will fail. The password plus authenticator-app backup should also be tried once. |
| Caddy certificate issuance | Not run at all (the https profile has not been started) | `docker compose logs caddy` shows the certificate obtained. Watch for Cloudflare token scope errors. Check renewal is on schedule in about two months (Caddy renews about 30 days before expiry). Keep the `caddy_data` volume. |
| UniFi Teleport | Not run (it is a UniFi feature; steps in remote-access.md section 7) | From mobile data, open the hub through WiFiman. Check that the firewall rule limits Teleport clients to 443 on the Mac mini, and that the name resolves through AdGuard. |
| Kiosk enrollment on the real screen | Tests for the enrollment view, cookie and audit entries | Enroll, reboot the kiosk computer and the screen is still enrolled; clear nothing by accident. After moving from `http://` to `https://`, the cookie must be set again. |
| Night mode and idle timers on real hardware | Tests that the page carries the settings; scripted browser checks on the MacBook | The panel is actually on at night, dims, wakes on one touch and does not press what is under the overlay. The kid (2 minute) and parent (5 minute) timers and the pager's return to Home. The kiosk computer's clock is right. |
| Swipe on real touch | Mouse and scripted scrolling only | Section 6. |
| The two-role database split with real passwords | The `ensure_app_db_role` command against a scratch database (this document) and in the test suite | After the first start, `docker compose logs web` shows "Database role 'hub_app' is ready" and the app works as `hub_app`. |
| Everything under `HUB_HTTPS=1` | Settings tests (`tests/test_https_pwa.py`) | Sign-in works, the PWA installs on an iPhone ("Add to Home Screen"), the kiosk cookie is set Secure. |

## 11. Final acceptance checklist

Tick these on the day. Anything that fails goes into the troubleshooting table (section 12) or the fallback below.

**Host**
- [ ] Mac mini restarts after a power cut and the hub, HA and AdGuard come back without anyone touching it
- [ ] FileVault and macOS automatic-update decisions recorded (section 3.2)
- [ ] The Mac mini, HA VM and kiosk computer have DHCP reservations or static IPs (`192.168.20.10`, `192.168.20.11`, `192.168.40.10`)
- [ ] Ports 80 and 443 were free on the Mac mini before Caddy started (section 4, step 6)
- [ ] `docker compose ps` shows `db` and `web` healthy (and `caddy` running)

**Hub**
- [ ] `.env` has `DJANGO_DEBUG=0`, a real `DJANGO_SECRET_KEY`, changed database passwords and is mode 600
- [ ] `https://hub.hladkygrant.com/healthz` returns `"status": "ok"` from a laptop on the Trusted VLAN
- [ ] `/healthz` shows `"ha": {"mode": "live", "ok": true}`
- [ ] `http://<Mac mini address>:8000` does **not** answer from another computer (`WEB_BIND=127.0.0.1`)
- [ ] Logs show "Database role 'hub_app' is ready"
- [ ] Every person has a real PIN, and **1234 is rejected** for every profile (confirm no profile still has the dev PIN)
- [ ] The HA `hub-service` user is not an administrator
- [ ] Scott and Kathleen can sign in with a passkey; the authenticator-app backup was tried once

**Kiosk**
- [ ] UniFi allows the kiosk to reach the Mac mini on 443, AdGuard on port 53 (UDP and TCP) and NTP (remote-access.md covers only the first)
- [ ] Kiosk computer boots straight into the hub and shows Home
- [ ] Kiosk OS automatic upgrades are off or deliberate (a Chromium update can change the flags' behavior)
- [ ] It recovers after a power cut with the Mac mini still starting up
- [ ] Screen is enrolled; a phone on the Kids VLAN opening the hub sees the "This screen isn't set up yet" page, not the family view
- [ ] All items in section 6 pass on the real touchscreen
- [ ] The display never blanks by itself; night mode dims it and a touch wakes it

**Home Assistant data**
- [ ] Agenda, week view, weather and shopping list match reality
- [ ] An event added from the kiosk shows up in Google Calendar; a shopping item added on the kiosk shows up in the HA app

**Backups**
- [ ] `scripts/backup-db.sh` has run on the Mac mini and the launchd job has run on its own once (and you know it stops if nobody is logged in)
- [ ] A copy of the backups is somewhere off the Mac mini
- [ ] A backup was restored into a scratch database and row counts matched
- [ ] A recent Home Assistant backup exists; `.env` secrets are in the password manager

**Fall back to mock mode if live mode misbehaves**

Mock mode keeps the family's screen working with fixture calendars, weather and a fixture shopping list while you fix HA. Chores, points, notes, PINs and themes are not affected (they are in Postgres).

```sh
# in .env set:  HA_MODE=mock
docker compose up -d            # recreates web with the new setting
curl -s https://hub.hladkygrant.com/healthz     # "mode": "mock"
```

Two things to know: the agenda and shopping list are fixture data while in mock mode, so items added to the shopping list there do not reach HA; and any profile that has no PIN gets `1234` on start (everyone should have a real PIN by now, so this should not apply). Switch back by setting `HA_MODE=live` and running `docker compose up -d` again.

## 12. Troubleshooting

⚠️ based on the code; confirm on the real system.

| Symptom | Likely cause | What to do |
|---|---|---|
| Kiosk shows "This screen isn't set up yet" (403) | The `fh_kiosk` cookie is missing: the Chromium profile was wiped, the screen was revoked under Parent tools, Screens, or the hub moved from `http://` to `https://` | Enroll again (section 5, step 9). If the screen was revoked on purpose, this is correct. |
| A phone or laptop sees the same 403 page | Correct: kiosk pages need an enrolled screen or a signed-in parent with a second factor (ADR 0002) | Sign in at `/account/login` for Parent tools; do not enroll a phone as a screen. |
| Passkey sign-in or registration fails | The page was opened by IP address or another hostname than `HUB_HOSTNAME`; or `HUB_HOSTNAME` was changed after passkeys were added; or plain HTTP | Use `https://hub.hladkygrant.com`. `HUB_ORIGINS` can add other allowed origins. After a hostname change, add the passkeys again, or sign in with the password plus authenticator code. |
| Browser: "Bad Request (400)" or "DisallowedHost" | The hostname used is not in `DJANGO_ALLOWED_HOSTS` (the hub hostname is added automatically) | Add it to `.env`, `docker compose up -d`. |
| Sign-in form fails with a CSRF error, or the session does not stick | `HUB_HTTPS=1` but the page was opened over plain HTTP (Secure cookies are not sent), or `HUB_HTTPS` is off while using HTTPS (CSRF origin) | Use the HTTPS URL. `HUB_HTTPS` and the URL must agree. |
| `docker compose ps` shows web restarting; logs mention `DJANGO_SECRET_KEY must be set` | `.env` is missing the key while `DJANGO_DEBUG=0` | Set it and `docker compose up -d`. |
| Web restarts; logs show a database password or role error | `MIGRATE_DATABASE_URL` password differs from the owner's real password (`POSTGRES_PASSWORD` is only read when the volume is first created) | Fix the URL, or change the password with `ALTER ROLE hub PASSWORD '...'` in `docker compose exec db psql -U hub`. |
| `/healthz` shows `"ha": {"ok": false, ...}` | HA is down or unreachable, token rejected (401), wrong `HA_URL` | See [ha-setup.md step 8](ha-setup.md#8-switch-family-hub-to-live-and-check-it). The kiosk keeps working with offline messages. |
| Agenda is empty but HA is fine | Calendar entities are named differently, or not enabled in HA | ha-setup.md step 3c; set each profile's calendar entity in the admin and `KIOSK_FAMILY_CALENDAR`. |
| Weather says "Weather unavailable" | `HA_WEATHER_ENTITY` is `weather.home` by default; HA's is usually `weather.forecast_home` | Set `HA_WEATHER_ENTITY=weather.forecast_home`. |
| Shopping list says it is offline | HA down, or `SHOPPING_LIST_ENTITY` wrong | Check `/healthz` and the entity. |
| "Too many tries. Try again in N minutes" on the PIN pad | Five wrong PINs; the lock lasts 5 minutes | Wait, or a parent clears it (Parent tools, People & PINs, Unlock). |
| Theme looks stale after a change | The kiosk checks every 10 minutes, and never reloads at night, while a PIN pad is open or while a field has focus | Wait, or reload the page. A 30-second preview reverts by itself. |
| Screen does not dim at 21:00 | The kiosk computer's clock is wrong, or `KIOSK_NIGHT_START`/`END` were changed; the page was left open from before a change | Check `timedatectl`; reload the page. |
| Screen is dark and a touch does nothing | The OS or panel switched the display off (night mode only dims in the page) | Section 5 step 6: disable display blanking. |
| Port 8000 answers from other computers | `WEB_BIND` is unset (default `0.0.0.0`), so the plain-HTTP app is exposed around Caddy | Set `WEB_BIND=127.0.0.1` in `.env`, `docker compose up -d`. Check with `docker compose port web 8000`. |
| Browser says the certificate is invalid; `docker compose logs caddy` shows ACME errors | Cloudflare token missing or without Zone, DNS, Edit on `hladkygrant.com`; the zone is not active; the machine cannot reach Let's Encrypt or Cloudflare outbound; wrong `ACME_EMAIL`/`HUB_HOSTNAME` | Fix `.env`, `docker compose up -d`. Do not delete `caddy_data` repeatedly. See remote-access.md steps 1, 2 and 5. |
| The name does not resolve on a device | The AdGuard rewrite is missing, or the device is not using AdGuard for DNS (VLAN DHCP settings) | remote-access.md step 3. From the device: `nslookup hub.hladkygrant.com 192.168.20.10`. |
| Kiosk shows Chromium's "can't reach this site" | The hub or the network was down when Chromium started, or the firewall blocks 443 from the IoT VLAN | Section 5, steps 8 and 10. Restart the kiosk service: `sudo systemctl restart hub-kiosk`. |
| Swiping does not work on the touchscreen but tabs do | The panel reports mouse events, or touch is disabled | Section 6, "If the screen sends mouse events". |
| Backup says `service "db" is not running` | OrbStack or the db container is stopped | `docker compose up -d db`, then run the backup again. A failed run leaves no partial file. |
| `pg_restore` ends with `errors ignored on restore` | Restoring over a database that already has the tables, or a dump with grants for a role that does not exist | Use the drop-and-recreate sequence with `--no-acl` in 7.5. |

## 13. Open improvements

Things this runbook works around that the app does not yet do. None of them exists today.

- **Kiosk enrollment without a keyboard.** A one-time enrollment code, or an on-screen keyboard, so the screen can be enrolled without a USB keyboard and a staff password.
- **Migrations in a one-shot service.** So the running web container never holds the database owner password (see the note in section 4, step 5).
- **Encrypted off-machine backups.** The backup script writes an unencrypted dump. `age`, `gpg` and Time Machine's disk encryption are options; none is chosen or wired in.
