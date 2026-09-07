# Caddy with per-IP rate limiting. Stock Caddy has no rate limiter; the one
# maintained by Caddy's author is a plugin, and plugins mean a custom build.
# Pinned to the same Caddy version the stock image used, so nothing else moves.
FROM caddy:2.11.3-builder-alpine AS builder
RUN xcaddy build v2.11.3 \
    --with github.com/mholt/caddy-ratelimit

FROM caddy:2.11.3-alpine
COPY --from=builder /usr/bin/caddy /usr/bin/caddy
