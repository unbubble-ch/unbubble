#!/usr/bin/env bash
# Activate the immutable images for one already-checked-out Git commit.
# Invoked by GitHub Actions after it fetches and checks out that exact SHA.
set -euo pipefail

SHA="${1:?usage: deploy-release.sh <40-character-git-sha>}"
[[ "${SHA}" =~ ^[0-9a-f]{40}$ ]] || { echo "invalid commit SHA: ${SHA}" >&2; exit 1; }

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "${REPO_DIR}"
[[ "$(git rev-parse HEAD)" == "${SHA}" ]] || { echo "checkout does not match ${SHA}" >&2; exit 1; }
[[ -f .env ]] || { echo ".env is missing" >&2; exit 1; }
[[ "$(stat -c %a .env)" == "600" ]] || { echo ".env must have mode 600" >&2; exit 1; }

COMPOSE=(docker compose --project-directory "${REPO_DIR}" -f docker-compose.yml)
PREVIOUS_TAG="$(sed -n 's/^IMAGE_TAG=//p' .env | tail -n 1)"
MIGRATED=false

prune_release_cache() {
	local keep_current="${1:-}"
	local keep_previous="${2:-}"
	local ref tag

	# The VPS only pulls release images, but historic SHA tags prevent Docker's
	# ordinary dangling-image cleanup from reclaiming them. Keep the deployed
	# release and one rollback release; remove only this project's unused tags.
	while IFS= read -r ref; do
		case "${ref}" in
			ghcr.io/*/unbubble-*:*) ;;
			*) continue ;;
		esac
		tag="${ref##*:}"
		if [[ "${tag}" == "${keep_current}" || "${tag}" == "${keep_previous}" ]]; then
			continue
		fi
		docker image rm "${ref}" >/dev/null 2>&1 || true
	done < <(docker images --format '{{.Repository}}:{{.Tag}}' | sort -u)
	docker image prune --force >/dev/null 2>&1 || true
	# Old local builds accounted for another 6.7 GB in the incident. Cache older
	# than one day cannot help a pull-only release and is safe to reclaim.
	docker builder prune --all --force --filter until=24h >/dev/null 2>&1 || true
}

restore_previous_images() {
	status=$?
	if [[ "${status}" -ne 0 && "${MIGRATED}" == false && -n "${PREVIOUS_TAG}" ]]; then
		echo "deploy failed before migration; restoring IMAGE_TAG=${PREVIOUS_TAG}" >&2
		sed -i "s|^IMAGE_TAG=.*|IMAGE_TAG=${PREVIOUS_TAG}|" .env
		IMAGE_TAG="${PREVIOUS_TAG}" "${COMPOSE[@]}" up -d --remove-orphans || true
	elif [[ "${status}" -ne 0 ]]; then
		# Past the migration there is no safe image rollback, but the writers
		# were stopped before it and nothing else brings them back. Leaving
		# them down means `web` serves 502s until a human notices, so start
		# whatever the current tag is and say plainly that it is unverified.
		echo "deploy failed after migration; restarting on IMAGE_TAG=${SHA} unverified" >&2
		echo "check the logs, and restore from the pre-migration backup if needed" >&2
		"${COMPOSE[@]}" up -d --remove-orphans || true
	fi
	exit "${status}"
}
trap restore_previous_images EXIT

echo "== reclaiming unused release storage"
prune_release_cache "${PREVIOUS_TAG}" "${SHA}"

echo "== pinning and pulling ${SHA} for preflight"
# Pull and contract-test the candidate while the currently serving stack is
# still online. The external provider check can be slow; keeping it before the
# quiesce step prevents Caddy from exposing a 502 during normal releases.
if grep -q '^IMAGE_TAG=' .env; then
	sed -i "s|^IMAGE_TAG=.*|IMAGE_TAG=${SHA}|" .env
else
	printf '\nIMAGE_TAG=%s\n' "${SHA}" >> .env
fi
export IMAGE_TAG="${SHA}"
"${COMPOSE[@]}" pull
echo "== checking inference provider contracts"
"${COMPOSE[@]}" run --rm dagster-code \
	uv run --no-sync python -m unbubble_pipeline.provider_check

echo "== canceling runs and quiescing writers"
"${COMPOSE[@]}" exec -T dagster-webserver \
	uv run --no-sync python -m unbubble_pipeline.ops cancel-in-flight \
	--reason "deploy ${SHA}" \
	|| echo "   (no running webserver to ask; continuing to the sweep)"
"${COMPOSE[@]}" stop api review-bot dagster-code dagster-webserver dagster-daemon ops-monitor

# Run workers are standalone containers, so the stop above does not reach them.
# Nothing may be writing across the schema change below; this catches a worker
# the launcher lost, which is the failure that started all of this on 27 August.
mapfile -t STRAGGLERS < <(docker ps -q -f label=unbubble.run)
if [[ "${#STRAGGLERS[@]}" -gt 0 ]]; then
	docker stop -t 10 "${STRAGGLERS[@]}" >/dev/null
	echo "   stopped ${#STRAGGLERS[@]} straggler(s)"
fi

echo "== creating verified pre-migration backup"
# On the first release there is no application stack yet. Starting only
# PostgreSQL initializes both empty databases, after which the same mandatory
# backup path used by every later release can run without a special bypass.
"${COMPOSE[@]}" up -d postgres
for _ in $(seq 1 30); do
	if "${COMPOSE[@]}" exec -T postgres pg_isready -U "$("${COMPOSE[@]}" exec -T postgres sh -euc 'printf %s "$POSTGRES_USER"')"; then
		break
	fi
	sleep 2
done
"${COMPOSE[@]}" exec -T postgres pg_isready -q -U \
	"$("${COMPOSE[@]}" exec -T postgres sh -euc 'printf %s "$POSTGRES_USER"')"
set -a
# shellcheck disable=SC1091
source .env
set +a
./deploy/scripts/configure-backup-remote.sh
./deploy/scripts/ensure-umami-db.sh
./deploy/scripts/backup.sh

echo "== migrating"
# Set before, not after. Alembic commits one revision at a time, so a failure
# on revision 3 of 5 leaves 1 and 2 applied -- and rolling the images back onto
# a partly-migrated schema gives a boot loop, because the API refuses to start
# unless the database is at head. The flag means "is an image rollback still
# safe", and attempting the migration is what ends that.
MIGRATED=true
"${COMPOSE[@]}" run --rm dagster-code sh -c \
	'cd packages/core && uv run --no-sync alembic upgrade head'

echo "== seeding reference data"
# The loader is idempotent and belongs in every release: a fresh database
# otherwise has the schema but no outlets, feeds or ratings, while an existing
# deployment would never receive reference-data updates committed with code.
"${COMPOSE[@]}" run --rm dagster-code uv run --no-sync unbubble-seed

echo "== activating"
# Every run created from here on belongs to this release; the Dagster check at
# the end asks only about those.
ACTIVATED_AT="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
"${COMPOSE[@]}" up -d --remove-orphans

echo "== waiting for readiness"
for service in api dagster-code; do
	running=""
	for _ in $(seq 1 60); do
		running="$("${COMPOSE[@]}" exec -T "${service}" sh -c 'printf %s "$UNBUBBLE_GIT_SHA"' 2>/dev/null || true)"
		[[ "${running}" == "${SHA}" ]] && break
		sleep 2
	done
	if [[ "${running}" != "${SHA}" ]]; then
		echo "${service} runs '${running}', expected '${SHA}'" >&2
		"${COMPOSE[@]}" ps >&2 || true
		"${COMPOSE[@]}" logs --tail=120 "${service}" >&2 || true
		exit 1
	fi
done

# The attempts inside the loop are expected to fail while the API boots, and
# each failure is a full traceback for a refused connection. Their stderr goes
# nowhere; the check after the loop is the authoritative one and stays loud, so
# an API that never came up still fails the release with its real error.
for _ in $(seq 1 60); do
	if "${COMPOSE[@]}" exec -T api python -c \
		"import urllib.request; urllib.request.urlopen('http://localhost:8000/ready', timeout=3)" \
		2>/dev/null; then
		break
	fi
	sleep 2
done
"${COMPOSE[@]}" exec -T api python -c \
	"import urllib.request; urllib.request.urlopen('http://localhost:8000/ready', timeout=3)"

# Already exported by the `source .env` above. Re-reading it with sed would
# hand back any surrounding quotes verbatim and build https://"unbubble.ch"/.
[[ -n "${SITE_DOMAIN:-}" ]] || { echo "SITE_DOMAIN is missing" >&2; exit 1; }
for path in /api/ready /; do
	# `|| true` so a DNS or connection failure reaches the comparison below as
	# an empty status. Without it the assignment fails under `set -e` and the
	# message this loop exists to print can never be reached.
	status="$(curl --silent --output /dev/null --write-out '%{http_code}' --max-time 15 "https://${SITE_DOMAIN}${path}" || true)"
	# Private-alpha deliberately protects both routes with Basic Auth. A 401
	# therefore proves that Caddy/TLS is serving; the internal API check above
	# remains the authoritative application readiness check.
	if [[ "${status}" != 200 && "${status}" != 401 ]]; then
		echo "public readiness ${path} returned HTTP ${status}" >&2
		exit 1
	fi
done

echo "== warming the page cache"
# The web container's render cache lives in process memory and starts empty on
# every release, so the first reader of each page waits for a full render
# (about 1.1 s for /de on production, about 70 ms once cached). The front pages
# and the newest stories are rendered here instead, from inside the container,
# before the first reader arrives.
#
# A failure here is reported and does not fail the release, which is a
# deliberate exception to "failures are loud" being "failures are fatal". By
# this point the release has migrated and passed readiness; an exit here would
# run the trap above and restart the very stack it just verified, and the cache
# would still be empty. A page that cannot render is a reader-facing fault the
# warm-up only happened to notice first, so it stays visible: as a ::warning::
# annotation on the GitHub Actions run, plus the per-page lines in its log.
if ! "${COMPOSE[@]}" exec -T -e WARM_HOST="${SITE_DOMAIN}" web \
	node --input-type=module - <deploy/scripts/warm-web-cache.mjs; then
	echo "::warning title=Page cache not warmed::Some pages failed to render after deploy ${SHA}; see 'warming the page cache' in this log. The first readers pay the uncached render."
fi

./deploy/scripts/install-backup-cron.sh
./deploy/scripts/install-ssh-alert-cron.sh

echo "== pruning superseded release images"
prune_release_cache "${SHA}" "${PREVIOUS_TAG}"

trap - EXIT

echo "== waiting for Dagster to start a run"
# Healthy containers do not mean a working pipeline. On 2026-10-03 a dependency
# bump left the daemon unable to launch any run for four hours while every
# check above passed. So the release submits one cheap run through the queue
# and waits until a run created since activation has started
# (unbubble_pipeline.launch_check says why that run and how long).
#
# Last, after the trap is cleared: the stack is migrated and serving, restarting
# it would not make the daemon launch, and the cron and image pruning above
# should not depend on Dagster. A failure here fails the workflow and leaves the
# stack as it is for an operator to read.
if ! "${COMPOSE[@]}" exec -T dagster-webserver \
	uv run --no-sync python -m unbubble_pipeline.ops await-launch \
	--since "${ACTIVATED_AT}" --probe; then
	echo "-- dagster-daemon log since ${ACTIVATED_AT}, lines that report a problem" >&2
	"${COMPOSE[@]}" logs --no-color --since "${ACTIVATED_AT}" dagster-daemon 2>&1 \
		| grep -iE 'error|exception|traceback|fail' | tail -n 40 >&2 || true
	echo "::error title=Dagster starts no run::Release ${SHA} is serving, but no Dagster run created since ${ACTIVATED_AT} started. Nothing is being ingested or written; see 'waiting for Dagster to start a run' in this log." >&2
	exit 1
fi

"${COMPOSE[@]}" ps
echo "deployed and verified ${SHA}"
