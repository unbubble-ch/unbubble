#!/usr/bin/env bash
# Restore both databases from one backup-set directory. Application services
# are quiesced first so DROP DATABASE cannot race active connections.
set -euo pipefail

SET_DIR="${1:?usage: restore.sh <backup-set-directory>}"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# Same reason as backup.sh: this has to work from a bare SSH command, which
# carries none of the deployment environment.
if [[ -f "${REPO_DIR}/.env" ]]; then
	set -a
	# shellcheck disable=SC1091
	source "${REPO_DIR}/.env"
	set +a
fi
COMPOSE=(docker compose --project-directory "${REPO_DIR}" -f "${REPO_DIR}/docker-compose.yml")

[[ -f "${SET_DIR}/application.dump" ]] || { echo "missing application.dump" >&2; exit 1; }
[[ -f "${SET_DIR}/dagster.dump" ]] || { echo "missing dagster.dump" >&2; exit 1; }
[[ -f "${SET_DIR}/umami.dump" ]] || { echo "missing umami.dump" >&2; exit 1; }
[[ -f "${SET_DIR}/SHA256SUMS" ]] || { echo "missing SHA256SUMS" >&2; exit 1; }
(
	cd "${SET_DIR}"
	sha256sum --check SHA256SUMS
)

APP_DB="$("${COMPOSE[@]}" exec -T postgres sh -euc 'printf %s "$POSTGRES_DB"')"
DAGSTER_DB="$("${COMPOSE[@]}" exec -T postgres sh -euc 'printf %s "$DAGSTER_POSTGRES_DB"')"
UMAMI_DB="${UMAMI_DB_NAME:?UMAMI_DB_NAME is missing}"
echo "This DROPS and recreates '${APP_DB}', '${DAGSTER_DB}' and '${UMAMI_DB}'."
read -r -p "Type all three names separated by spaces to confirm: " CONFIRM
[[ "${CONFIRM}" == "${APP_DB} ${DAGSTER_DB} ${UMAMI_DB}" ]] || { echo "aborted"; exit 1; }

SERVICES=(api web umami review-bot dagster-code dagster-webserver dagster-daemon ops-monitor)

# A half-restored database must not be served. The trap restarts the stack only
# on a clean exit; otherwise it leaves everything down and says what to do,
# because `pg_restore` loads rows before it fails and the alternative is
# publishing the wreckage to readers.
finish() {
	local status=$?
	if [[ "${status}" -eq 0 ]]; then
		"${COMPOSE[@]}" up -d "${SERVICES[@]}"
	else
		echo "restore failed (exit ${status}); services left stopped on purpose." >&2
		echo "The databases are empty or partial. Restore another set, then:" >&2
		echo "  docker compose up -d ${SERVICES[*]}" >&2
	fi
	return "${status}"
}
trap finish EXIT

# Cancel through the launcher first, while the webserver is still up to be
# asked, then stop the services, then sweep. Dagster run workers are
# standalone containers rather than compose services, so `compose stop` never
# touches them, and one still writing during dropdb leaves a database that is
# neither the backup nor what preceded it.
"${COMPOSE[@]}" exec -T dagster-webserver uv run --no-sync python -m unbubble_pipeline.ops \
	cancel-in-flight --reason "cancelled before a database restore" \
	|| echo "   (no running webserver to ask; continuing to the sweep)"

"${COMPOSE[@]}" stop "${SERVICES[@]}"

mapfile -t RUN_CONTAINERS < <(docker ps -q -f label=unbubble.run)
if [[ "${#RUN_CONTAINERS[@]}" -gt 0 ]]; then
	docker stop -t 10 "${RUN_CONTAINERS[@]}" >/dev/null
fi
mapfile -t RUN_CONTAINERS < <(docker ps -q -f label=unbubble.run)
[[ "${#RUN_CONTAINERS[@]}" -eq 0 ]] || {
	echo "run containers still alive, refusing to restore: ${RUN_CONTAINERS[*]}" >&2
	exit 1
}

restore_database() {
	local database="$1"
	local dump="$2"
	"${COMPOSE[@]}" exec -T postgres sh -euc \
		'dropdb --force --if-exists --username "$POSTGRES_USER" "$1" && createdb --username "$POSTGRES_USER" "$1"' \
		sh "${database}"
	# --single-transaction with --exit-on-error so a failure leaves the freshly
	# created database empty rather than half-loaded: an empty database is
	# obviously broken, a half-loaded one looks like data.
	"${COMPOSE[@]}" exec -T postgres sh -euc \
		'pg_restore --no-owner --single-transaction --exit-on-error \
			--username "$POSTGRES_USER" --dbname "$1"' \
		sh "${database}" < "${dump}"
}

restore_database "${APP_DB}" "${SET_DIR}/application.dump"
restore_database "${DAGSTER_DB}" "${SET_DIR}/dagster.dump"
restore_database "${UMAMI_DB}" "${SET_DIR}/umami.dump"

echo "restored application, Dagster and Umami databases from ${SET_DIR}"
echo "Qdrant is derived data: launch the embedding backfill to rebuild vectors."
