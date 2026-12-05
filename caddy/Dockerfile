# Caddy with one DNS provider plugin, for Let's Encrypt via the DNS-01 challenge
# (ADR 0004). Nothing on the internet ever connects in: Caddy only calls the
# DNS provider's API and Let's Encrypt, outbound.
ARG CADDY_VERSION=2
FROM caddy:${CADDY_VERSION}-builder AS build
ARG CADDY_DNS_MODULE=github.com/caddy-dns/cloudflare
RUN xcaddy build --with ${CADDY_DNS_MODULE}

FROM caddy:${CADDY_VERSION}
COPY --from=build /usr/bin/caddy /usr/bin/caddy
COPY Caddyfile /etc/caddy/Caddyfile
