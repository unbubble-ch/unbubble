#!/usr/bin/env bash
# Build, cancel in-flight runs, recreate, verify. The only supported way to put
# new code into the running stack.
#
# Why each step exists (all from 2026-08-27):
#   build      `up -d` alone does not rebuild; three containers ran a two-day-old
#              image while the API beside them was rebuilt three times.
#   cancel     run workers are children of dagster-code; recreating it orphans
#              them as STARTED forever and they hold concurrency slots.
#   verify     the container states which commit it runs; a mismatch here is
#              a failed deploy, not a warning.
set -euo pipefail
cd "$(dirname "$0")/../.."

SHA=$(git rev-parse --short HEAD)
# Uncommitted changes ship too, so say so: a container reporting a clean SHA
# while running edits nobody committed would defeat the point of the check.
[[ -n "$(git status --porcelain)" ]] && SHA="${SHA}-dirty"
export GIT_SHA="$SHA" IMAGE_TAG="$SHA"
COMPOSE=(docker compose -f docker-compose.yml)
[[ -f docker-compose.local.yml && "${UNBUBBLE_ENVIRONMENT:-local}" == "local" ]] && COMPOSE+=(-f docker-compose.local.yml)

echo "== building $SHA"
"${COMPOSE[@]}" build api web dagster-code ops-monitor caddy

echo "== cancelling in-flight runs"
"${COMPOSE[@]}" exec -T dagster-webserver uv run --no-sync python -m unbubble_pipeline.ops \
  cancel-in-flight --reason "deploy of $SHA recreates the code server" || echo "   (no running webserver to ask; continuing)"

echo "== stopping run containers that outlived their runs"
# Nothing may be executing across a schema change or an image swap. Cancel above
# terminates through the launcher; this catches a worker the launcher lost.
stragglers=$(docker ps -q -f label=unbubble.run)
if [[ -n "$stragglers" ]]; then docker stop -t 10 $stragglers >/dev/null && echo "   stopped $(echo "$stragglers" | wc -l) straggler(s)"; else echo "   none"; fi

echo "== migrating the database"
# Between cancelling runs and recreating containers nothing is writing, which is
# the only safe moment for a schema change. The API refuses to start unless the
# database is at the migration head, so a forgotten migration used to surface as
# a boot loop after the deploy rather than a step in it.
make -s migrate

echo "== pinning IMAGE_TAG=$SHA in .env"
# So that any later plain `docker compose up -d` -- by a person, a script or a
# reboot -- uses the deployed image, not `latest`. A test script that recreated
# one container without exporting IMAGE_TAG rolled it back to a three-day-old
# image this way on 2026-08-27, while the SHA check passed vacuously.
if grep -q '^IMAGE_TAG=' .env 2>/dev/null; then sed -i "s|^IMAGE_TAG=.*|IMAGE_TAG=$SHA|" .env; else echo "IMAGE_TAG=$SHA" >> .env; fi

echo "== recreating"
# DEPLOY_WEB=false in .env keeps the Nuxt container down: another agent may be
# running the frontend itself (2026-08-28), and a deploy must not take the port
# back from under it. Everything else is recreated as usual.
if grep -qE '^DEPLOY_WEB=false' .env 2>/dev/null; then
  echo "   DEPLOY_WEB=false: leaving the web container down"
  "${COMPOSE[@]}" up -d --remove-orphans --scale web=0
else
  "${COMPOSE[@]}" up -d --remove-orphans
fi

echo "== verifying"
for svc in dagster-code api; do
  for _ in $(seq 1 30); do
    running=$("${COMPOSE[@]}" exec -T "$svc" sh -c 'echo "$UNBUBBLE_GIT_SHA"' 2>/dev/null || true)
    [[ -n "$running" ]] && break; sleep 2
  done
  if [[ "$running" != "$SHA" ]]; then
    echo "!! $svc runs '$running', expected '$SHA' -- deploy FAILED"; exit 1
  fi
  echo "   $svc = $SHA"
done
echo "== pruning old unbubble images"
# Each deploy leaves ~3 GB of SHA-tagged images behind; over weeks that alone
# fills a VPS disk. Keep `latest`, the deployed SHA and the two newest before
# it per repository (so a rollback is one `IMAGE_TAG=` away), drop the rest.
# Only our own repositories are touched -- never a global prune.
for repo in unbubble-api unbubble-pipeline unbubble-web unbubble-review-bot; do
  # `grep -v` exits 1 when nothing is left to prune, which under pipefail
  # aborted deploy #9 *after* it had succeeded -- hence the `|| true`.
  stale=$(docker images "ghcr.io/unbubble/$repo" --format '{{.Tag}}' 2>/dev/null \
    | { grep -vE "^(latest|<none>|$SHA)$" || true; } | tail -n +3)
  for tag in $stale; do
    docker image rm "ghcr.io/unbubble/$repo:$tag" >/dev/null 2>&1 && echo "   removed $repo:$tag"
  done
done
docker image prune -f --filter "label=org.opencontainers.image.source=unbubble" >/dev/null 2>&1 || true
echo "== deployed $SHA"
