# ADR 0004: HTTPS, phones and remote access

- Status: **Accepted** (Scott chose A1 and B1, 2026-12-05). The domain and DNS provider are still to be named.
- Date: 2026-12-05

## Context

- Milestone 14 brings Family Hub to phones, iPads and laptops as an installable PWA. Scott wants to run **Parent tools from his phone or laptop, including away from home** (2026-12-05).
- Today the app serves plain HTTP on port 8000. PWAs (service workers) and passkeys both need HTTPS with a certificate the device already trusts.
- CLAUDE.md network: UniFi VLANs (Trusted 10, Servers 20, Kids 30, IoT 40, Guest 50). Kids reach the app only on 443. AdGuard Home at `192.168.20.10` is the LAN's DNS.
- Gateway: a UniFi Dream Machine Pro today. A separate network plan may add pfSense, so the remote-access choice should survive a gateway change.
- Rules that constrain this: never expose the app (or HA) to the internet; no new outbound calls from the app without asking; ask before adding dependencies.

## Part A: HTTPS on the home network

Caddy (one more container in compose) terminates TLS on 443 and proxies to the app. The question is where the certificate comes from.

| Option | How | Pros | Cons |
|---|---|---|---|
| **A1. Real domain + DNS-01 (recommended)** | A subdomain you own, e.g. `hub.home.<yourdomain>`. Caddy gets a Let's Encrypt cert through the DNS provider's API (no open ports). AdGuard rewrites the name to the Mac mini's LAN IP. | Trusted by every device with no setup; passkeys bind to a stable name; same URL at home and over VPN | Needs a domain (about $10-15/yr) and a DNS API token scoped to one zone; Caddy image must include the DNS plugin (custom build); Let's Encrypt and the DNS API are new outbound calls **from Caddy, not the app**; the name shows up in public certificate logs (not the IP) |
| A2. Caddy's own CA (`tls internal`) | Caddy signs certs with a local root CA | No domain, no outbound calls | The root must be installed and trusted on every phone, iPad, laptop and the kiosk; iOS needs a profile plus a manual trust toggle; each new device repeats it |
| A3. Tailscale HTTPS (`*.ts.net`) | Tailscale issues a cert for the Mac mini's tailnet name | Zero cert work | Only works for devices on the tailnet, so the kiosk and kids' devices would need Tailscale too |

## Part B: Reaching it away from home

| Option | How | Pros | Cons |
|---|---|---|---|
| **B1. UniFi Teleport (recommended while the UDM Pro is the gateway)** | One-click WireGuard VPN on the UDM Pro; a 24-hour invite adds it to the WiFiman app on a phone or laptop | No new vendor or account; no port forwarding; WireGuard; per-device revoke in UniFi; Scott already runs UniFi | Tied to a UniFi gateway: if pfSense becomes the router, this goes away; needs the WiFiman app; whole-network access unless firewall rules narrow the VPN clients |
| B2. WireGuard VPN server on the gateway | UniFi's (or later pfSense's) WireGuard server with per-device configs | Standard WireGuard; survives a move to pfSense (re-created there); any WireGuard client | Needs a forwarded UDP port and dynamic DNS; manual peer/config management |
| B3. Tailscale | Tailscale on the Mac mini (subnet router or just the host) and on parents' devices | Survives any gateway change; ACLs can allow only parents' devices to reach port 443 on the Mac mini; no open ports | A third-party coordination service and account; a new agent on the Mac mini; free plan limits are fine for a household |
| B4. Cloudflare Tunnel + Access | Cloudflare proxies a public hostname to the Mac mini, gated by Cloudflare Access | Works from any browser, no VPN app | **Puts the app on the internet** (behind Cloudflare's login); Cloudflare terminates TLS and sees every page; conflicts with "never expose to the internet". Not recommended |

## Part C: Who can reach what (applies to every option)

- **Remote access is parents only.** VPN clients land in their own subnet, and a firewall rule lets them reach only the Mac mini on 443 (and HA on 8123 if Scott wants it). Kids' devices never get VPN invites.
- **The app tells kiosk, home and remote apart by login, not by network.** Kiosk pages still need an enrolled screen (ADR 0002). Parent tools off the kiosk need a real parent login (ADR 0005). A request is never trusted because of its source IP.
- **Parent tools get a phone and laptop layout** at the same URLs. Kids' devices on VLAN 30 can log in to their own views later; they never see Parent tools.

## Decision (proposed)

1. **A1 (chosen by Scott, 2026-12-05):** Caddy with Let's Encrypt via DNS-01 on a subdomain Scott owns, plus an AdGuard DNS rewrite. Fallback: A2 if he'd rather not use a domain.
2. **B1 now (chosen by Scott, 2026-12-05):** UniFi Teleport for Scott's and Kathleen's devices, restricted by a firewall rule to the Mac mini on 443. **Move to B3 (Tailscale)** if the network plan replaces the UDM Pro with pfSense. B2 also works on pfSense if he prefers no third party.
3. **No B4.**
4. Setup steps (UniFi, AdGuard, DNS provider) go in `docs/remote-access.md`. This repo never configures the gateway or DNS itself, so nothing here talks to the UDM Pro.

## Consequences

- A new `caddy` service in `docker-compose.yml` (a built image with one DNS plugin) and secrets in `.env`: `ACME_EMAIL` and a zone-scoped DNS API token.
- `DJANGO_ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` get the hub hostname; secure cookies (`SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`) and HSTS go on with TLS.
- The kiosk moves to the `https://` URL and is re-enrolled once, because the cookie becomes Secure.
- The separate non-owner database role (open follow-up from milestone 5) lands in the same milestone.
