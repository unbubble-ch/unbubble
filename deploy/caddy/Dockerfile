# Caddy with per-IP rate limiting. Stock Caddy has no rate limiter; the one
# maintained by Caddy's author is a plugin, and plugins mean a custom build.
# Pinned to the same Caddy version the stock image used, so nothing else moves.
#
# The builder's tag matches the Caddy version because the binary's Go standard
# library comes from it: the 2.11.8 builder's Go 1.27.3 compiled a 2.11.9
# binary that scanners rightly flagged for net/http and crypto fixes.
FROM caddy:2.11.9-builder-alpine@sha256:9b3b78b3c3217d80a9c3b1ed0bef225f88a08b13b6ab49d2acb9c25236ce2d8b AS builder
# Caddy 2.11.9's go.mod requires x/net v0.60.0 and compress v1.20.1, both with
# fixed CVEs. --replace pins the fixed versions; --with would also add an
# import of the module root, which fails for modules like golang.org/x/net
# that have none. A replace is exact, so it would also hold these modules
# below whatever a newer Caddy requires: delete both lines when bumping Caddy
# past 2.11.9, then rescan (`make scan-images`) to see whether they are still
# needed.
RUN xcaddy build v2.11.9 \
    --with github.com/mholt/caddy-ratelimit \
    --replace golang.org/x/net=golang.org/x/net@v0.64.0 \
    --replace github.com/klauspost/compress=github.com/klauspost/compress@v1.20.2

FROM caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0
# Alpine publishes busybox and OpenSSL fixes before the Caddy image is rebuilt.
# Changes once a week in release builds, so this layer is not cached forever.
ARG SECURITY_REFRESH=""
RUN apk upgrade --no-cache
COPY --from=builder /usr/bin/caddy /usr/bin/caddy
