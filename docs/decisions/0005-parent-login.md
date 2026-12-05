# ADR 0005: Parent login on phones and laptops

- Status: **Accepted** (Scott approved passkeys + TOTP backup and the dependencies, 2026-12-05)
- Date: 2026-12-05

## Context

- ADR 0002 keeps PINs as a kiosk-only convenience. Off the kiosk, every request needs real authentication.
- Parent tools change chores, points, PINs and screens, and in Phase 3 screen time. They will now be reachable from phones, laptops and, over the VPN (ADR 0004), from outside the house.
- Scott is a security architect. Phishing-resistant MFA is the bar.

## Options

| Option | Pros | Cons |
|---|---|---|
| **Passkeys (WebAuthn) as the sign-in, password + TOTP as the backup (recommended)** | Phishing-resistant; Face ID / Touch ID on Apple devices; passkeys sync through iCloud Keychain | New dependencies; needs HTTPS on a stable hostname (ADR 0004 A1) |
| Password + TOTP only | Smaller change; works without a stable hostname | Phishable; codes on every sign-in |
| Password only (Django's built-in) | No new dependency | Below the bar for a remotely reachable admin |

## Decision (proposed)

1. **One Django user per parent**, linked to their Profile. Kids get no remote login in this milestone.
2. **Passkeys** through `django-otp-webauthn`, which brings `django-otp` and `py_webauthn`. It supports Django 5.2+, passwordless sign-in and use as a second factor. The relying-party ID is the hub hostname from ADR 0004.
3. **Backup:** a long password plus TOTP (`django-otp`'s TOTP device). This is for a new phone or a lost passkey, and is enrolled at the same time.
4. **Sessions:** remote parent sessions last 12 hours with a 30-minute idle timeout. Signing in again with a passkey is required before changing PINs, revoking screens or (Phase 3) screen time. Cookies are Secure, HttpOnly and SameSite=Lax.
5. **Rate limits and audit:** 5 failed sign-ins per account lock it for 15 minutes. Every sign-in, failure, lockout, passkey add/remove and TOTP reset is audit-logged (no secrets in metadata).
6. **Recovery:** Scott (admin) can reset Kathleen's factors from the Django admin, and the reset is audited. Scott's own recovery is `manage.py` on the Mac mini.

## Dependencies to approve

- `django-otp-webauthn` 0.10.x (pre-1.0, lists Django 6.1 support; pulls in `django-otp` and `webauthn` (py_webauthn), which uses `cryptography` and `cbor2`)
- Caddy image with one DNS provider plugin (ADR 0004 A1). This is a container, not a Python package.

## Consequences

- The kiosk keeps PINs and enrolled screens exactly as they are. Signing in on a phone never unlocks kiosk PIN flows.
- Login pages are server-rendered with htmx and a small passkey script, which comes vendored from the package (no CDN).
