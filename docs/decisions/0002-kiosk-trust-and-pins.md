# ADR 0002: Kiosk trust, PINs and sessions

- Status: Accepted with milestone 4 (Scott reviews in the PR)
- Date: 2026-12-04

## Context

CLAUDE.md says the kiosk opens to a shared family view, a 4-digit PIN opens a person's view, PINs are a convenience boundary rather than authentication, and anything touching screen time or settings needs a parent PIN. Kids can reach the app from the Kids VLAN on 443, and the app will also serve phones as a PWA. Without a device check, any device that can reach the app sees the family view and can try PINs.

## Decision

1. **Enrolled kiosk devices.** A parent enrolls a screen once: signed in to Django (staff account), they open `/kiosk/enroll` on that screen and name it ("Front door"). The app sets a long-lived `fh_kiosk` cookie holding a random 256-bit token; only its SHA-256 hash is stored (`KioskDevice`). Devices can be revoked in the Django admin, which also records last-seen times.
2. **Kiosk pages require an enrolled device or a signed-in staff user** when `KIOSK_REQUIRE_DEVICE` is on. It defaults to on whenever `DJANGO_DEBUG` is off; in local dev (`DJANGO_DEBUG=1`) it is off so `docker compose up` shows the kiosk immediately.
3. **PINs only work on an enrolled kiosk** (under the same setting). A PIN selects whose view to show; it is not a login. It does not create a Django user session and grants nothing outside the kiosk pages.
4. **PIN storage and limits.** PINs are exactly 4 digits, hashed with Django's password hashers. After 5 wrong tries a profile is locked for 5 minutes; a correct PIN resets the count. Limits are per profile, stored in Postgres.
5. **Kiosk sessions.** The selected profile lives in the Django session with a last-activity time. Kid sessions end after 2 minutes idle (CLAUDE.md); parent sessions after 5 minutes (`KIOSK_PARENT_IDLE_SECONDS`), since the screen is shared. The browser returns to the family view on idle, and the server enforces the same limits on every request.
6. **Phones get real login later** (milestone 14, with TLS): Django authentication per person, never PIN-only. Nothing in this ADR exposes kiosk views to non-enrolled devices.
7. **Audit.** PIN lockouts are logged now and move to the audit log in milestone 5; device enrollment and revocation are audit events there too.

## Consequences

- A kid on the Kids VLAN who browses to the app sees an "This screen isn't set up" page, not the family view, once `DJANGO_DEBUG` is off.
- Enrolling a screen needs a staff account with a second factor (ADR 0005): create Scott's sign-in with `docker compose exec web python manage.py parent_login scott` and add an authenticator app or passkey. See [docs/go-live.md](../go-live.md).
- Clearing the kiosk browser's cookies un-enrolls it; re-enroll from the same page.
- A 4-digit PIN with a 5-try lockout allows at most 5 guesses per 5 minutes per profile (about 1,440 a day), which is acceptable for a convenience boundary and is why settings and screen time also require a parent PIN plus audit logging.

## Alternatives considered

- **IP allow-list for the kiosk (192.168.40.10):** simple, but breaks behind the planned Caddy proxy unless forwarded headers are trusted carefully, and fails if the kiosk's address changes. Can be added later as a second factor.
- **Client certificates (mTLS) on the kiosk:** strongest, but needs the TLS milestone and is fiddly in Chromium kiosk mode. Revisit with milestone 14.
- **No device check:** rejected; PINs alone would be exposed to every device on the Kids and Trusted VLANs.
