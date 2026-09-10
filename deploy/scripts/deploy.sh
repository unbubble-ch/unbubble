#!/usr/bin/env bash
# Build, cancel in-flight runs, recreate, verify -- for a stack running on this
# machine. Production is deployed by CI only (docs/deployment.md); nothing here
# pulls a published image, and the migration below runs host-side alembic.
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
# Read from .env, not the ambient shell: UNBUBBLE_ENVIRONMENT=production lives
# in the VPS's .env, and defaulting to "local" made the guard claim the opposite
# of the truth on the only machine where being wrong matters. docker-compose.
# local.yml is committed, so it is present there too.
ENVIRONMENT="$(sed -n 's/^UNBUBBLE_ENVIRONMENT=//p' .env 2>/dev/null | tail -n 1)"
ENVIRONMENT="${ENVIRONMENT//\"/}"
ENVIRONMENT="${ENVIRONMENT//\'/}"
ENVIRONMENT="${ENVIRONMENT:-${UNBUBBLE_ENVIRONMENT:-local}}"
if [[ "$ENVIRONMENT" != "local" ]]; then
  echo "!! .env says UNBUBBLE_ENVIRONMENT=$ENVIRONMENT; this script builds and" >&2
  echo "   migrates without a backup and is for local stacks only." >&2
  echo "   Deploy production through CI (see docs/deployment.md)." >&2
  exit 1
fi
COMPOSE=(docker compose -f docker-compose.yml)
[[ -f docker-compose.local.yml ]] && COMPOSE+=(-f docker-compose.local.yml)

echo "== building $SHA"
"${COMPOSE[@]}" build api web dagster-code caddy

echo "== cancelling in-flight runs"
"${COMPOSE[@]}" exec -T dagster-webserver uv run --no-sync python -m unbubble_pipeline.ops \
  cancel-in-flight --reason "deploy of $SHA recreates the code server" || echo "   (no running webserver to ask; continuing)"

echo "== stopping run containers that outlived their runs"
# Nothing may be executing across a schema change or an image swap. Cancel above
# terminates through the launcher; this catches a worker the launcher lost.
mapfile -t stragglers < <(docker ps -q -f label=unbubble.run)
if [[ "${#stragglers[@]}" -gt 0 ]]; then
  docker stop -t 10 "${stragglers[@]}" >/dev/null
  echo "   stopped ${#stragglers[@]} straggler(s)"
else
  echo "   none"
fi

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
# printf with a leading newline, as deploy-release.sh does: a bare `echo >>`
# onto a file whose last line lacks one produces `LAST=valueIMAGE_TAG=abc123`.
if grep -q '^IMAGE_TAG=' .env 2>/dev/null; then
  sed -i "s|^IMAGE_TAG=.*|IMAGE_TAG=$SHA|" .env
else
  printf '\nIMAGE_TAG=%s\n' "$SHA" >> .env
fi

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
    # Wait for the expected value, not for any value: a container still
    # reporting the previous SHA used to break the loop and fail the deploy.
    [[ "$running" == "$SHA" ]] && break; sleep 2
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
# Owner from .env, because compose builds these as ghcr.io/${GHCR_OWNER}/...
# and a hardcoded owner silently prunes nothing once that is set. review-bot is
# not a repository of its own -- it runs the pipeline image -- and caddy became
# one when it joined the release matrix.
OWNER="$(sed -n 's/^GHCR_OWNER=//p' .env 2>/dev/null | tail -n 1)"
OWNER="${OWNER//\"/}"
OWNER="${OWNER:-unbubble}"
for repo in unbubble-api unbubble-pipeline unbubble-web unbubble-caddy; do
  # `grep -v` exits 1 when nothing is left to prune, which under pipefail
  # aborted deploy #9 *after* it had succeeded -- hence the `|| true`.
  stale=$(docker images "ghcr.io/$OWNER/$repo" --format '{{.Tag}}' 2>/dev/null \
    | { grep -vE "^(latest|<none>|$SHA)$" || true; } | tail -n +3)
  for tag in $stale; do
    docker image rm "ghcr.io/$OWNER/$repo:$tag" >/dev/null 2>&1 && echo "   removed $repo:$tag"
  done
done
echo "== deployed $SHA"
