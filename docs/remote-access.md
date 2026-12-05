# HTTPS, phones and remote access (setup)

How to put Family Hub on `https://hub.hladkygrant.com` at home and over UniFi Teleport (ADR 0004). Nothing here opens a port to the internet. Read it through once before starting. The order matters, and step 1 touches the domain's live DNS.

**What you end up with**

| Piece | Where |
|---|---|
| DNS for `hladkygrant.com` | Cloudflare (free plan); GoDaddy stays the registrar |
| Certificate for `hub.hladkygrant.com` | Let's Encrypt, issued and renewed by Caddy through Cloudflare's API |
| The name `hub.hladkygrant.com` | Answered by AdGuard Home with the Mac mini's LAN address; **no public A record** |
| Away from home | UniFi Teleport on the UDM Pro, allowed to reach only the Mac mini on 443 |

## 1. Move the domain's DNS to Cloudflare

Do this when nothing else is changing, and check email afterwards. A nameserver change can take a few hours to settle.

1. **Write down what you have.** In GoDaddy, open **Domains → hladkygrant.com → DNS** and export or screenshot every record. Pay most attention to **MX**, **TXT** (SPF, DKIM, DMARC, site verifications) and **CNAME** records. If the domain sends or receives email (Google Workspace, iCloud custom domain, Fastmail…), those records must come across exactly.
2. Create a free Cloudflare account and **Add a domain → hladkygrant.com → Free plan**. Cloudflare scans and imports the existing records.
3. **Compare** Cloudflare's imported list with your notes from step 1. Add anything missing. For mail records and anything else that isn't a website, set the proxy status to **DNS only** (grey cloud).
4. Cloudflare shows two nameservers (for example `xxx.ns.cloudflare.com`). In GoDaddy: **Domains → hladkygrant.com → DNS → Nameservers → Change → I'll use my own nameservers**, and enter Cloudflare's two.
5. Turn off DNSSEC at GoDaddy first if it's on. Turn it on again from Cloudflare once the zone is active.
6. Wait for Cloudflare to say the zone is **Active** (minutes to a few hours). Send a test email to and from the domain.

You don't need to add any record for `hub`. The hub's name only resolves inside your network (step 3).

## 2. A Cloudflare token that can only do this

1. Cloudflare: **My Profile → API Tokens → Create Token → Create Custom Token**.
2. Name: `family-hub-caddy`. Permissions: **Zone → DNS → Edit**. Zone resources: **Include → Specific zone → hladkygrant.com**. Optionally add **Client IP Address Filtering** with your home's public IP.
3. Create it and copy the token. Cloudflare shows it once.
4. Put it in `.env` on the Mac mini, and nowhere else:

   ```sh
   COMPOSE_PROFILES=https
   HUB_HOSTNAME=hub.hladkygrant.com
   HUB_HTTPS=1
   DJANGO_DEBUG=0
   DJANGO_SECRET_KEY=<a long random string>
   WEB_BIND=127.0.0.1
   ACME_EMAIL=<your email, for Let's Encrypt expiry notices>
   CADDY_DNS_PROVIDER=cloudflare
   CADDY_DNS_TOKEN=<the token>
   ```

If the token ever leaks, delete it in Cloudflare and make a new one. It can only change DNS records on this one zone, and Cloudflare's audit log shows what it did.

## 3. The name at home: an AdGuard rewrite

AdGuard Home (`192.168.20.10`) is the LAN's DNS. Point the hub's name at the Mac mini:

1. AdGuard → **Filters → DNS rewrites → Add DNS rewrite**.
2. Domain `hub.hladkygrant.com`, answer: the Mac mini's address on the Servers VLAN.
3. If AdGuard has rebind protection on, it allows rewrites. If a device still can't resolve the name, check the device is using AdGuard for DNS (VLAN DHCP settings in UniFi).

The certificate's name appears in public certificate-transparency logs. The name does, the address doesn't, since there's no public record.

## 4. Firewall: who reaches port 443

In UniFi (**Settings → Security → Traffic & Firewall Rules**, or the zone-based firewall on newer UniFi Network versions):

- **Trusted (10)** and **Kids (30)** → Mac mini **TCP 443** allowed. CLAUDE.md: kids reach the app only on 443.
- **IoT (40)**: the kiosk at `192.168.40.10` → Mac mini **TCP 443** allowed.
- **Teleport clients** → Mac mini **TCP 443** allowed. Add HA on 8123 only if you want it. Block everything else from Teleport clients to your VLANs.
- Port **8000** on the Mac mini: no rule needed. With `WEB_BIND=127.0.0.1` only the Mac mini itself can reach it.
- Nothing forwarded from the internet. Caddy only makes outbound calls, to Let's Encrypt and Cloudflare's API.

## 5. Start it

```sh
docker compose up -d --build
docker compose logs -f caddy      # look for "certificate obtained successfully"
curl -s https://hub.hladkygrant.com/healthz
```

The first certificate takes up to a minute while Let's Encrypt checks the DNS record. Caddy renews it automatically about 30 days before it expires.

## 6. Move the kiosk and phones over

- **Kiosk:** point Chromium at `https://hub.hladkygrant.com`, then enroll the screen again (`/kiosk/enroll`, signed in as Scott). The old cookie was set over plain HTTP. Revoke the old screen in **Parent tools → Screens**.
- **Parents:** sign in at `https://hub.hladkygrant.com/account/login` and add a passkey (README: "Parent sign-in on phones and laptops"). Passkeys made on `localhost` don't carry over; they are tied to the hostname.
- **Install it:** Safari → Share → **Add to Home Screen**. On a laptop, use Chrome or Edge's install button. It opens Parent tools full screen.

## 7. Teleport (away from home)

1. UniFi Network → **Settings → VPN → Teleport** → enable.
2. **Generate invitation** (valid 24 hours, one device each) for Scott's phone, Kathleen's phone, and any laptops. Open it on that device; it installs the WiFiman app.
3. Check the Teleport client gets AdGuard as its DNS server, so `hub.hladkygrant.com` resolves. If not, set the Teleport network's DNS to `192.168.20.10`.
4. Test from mobile data: WiFiman → connect → open the installed app.

Revoke a lost device in UniFi under **Client Devices**, and remove its passkey in Family Hub (**🔐 Sign-in → Remove**).

## 8. The database role (recommended with HTTPS)

The app can run as a database role that owns nothing, so even a bug in the app can't drop the triggers that keep the audit log and the points ledger append-only.

```sh
# .env
MIGRATE_DATABASE_URL=postgres://hub:<owner password>@db:5432/hub
DATABASE_URL=postgres://hub_app:<a new long password>@db:5432/hub
```

On start, migrations run as the owner, then `ensure_app_db_role` creates or updates `hub_app` with row access only. The app then runs as `hub_app`. Change the owner password from the default `hub` first: set `POSTGRES_PASSWORD` before the first start, or run `ALTER ROLE hub PASSWORD '...'` in `docker compose exec db psql -U hub`.
