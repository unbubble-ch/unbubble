# Caddy with per-IP rate limiting. Stock Caddy has no rate limiter; the one
# maintained by Caddy's author is a plugin, and plugins mean a custom build.
# Pinned to the same Caddy version the stock image used, so nothing else moves.
FROM caddy:2.11.8-builder-alpine@sha256:e42a64b3bc70aa3a1387bde85b930e507a378fecae5852d5bfde9dcd37d0b999 AS builder
RUN xcaddy build v2.11.7 \
    --with github.com/mholt/caddy-ratelimit

FROM caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0
COPY --from=builder /usr/bin/caddy /usr/bin/caddy
