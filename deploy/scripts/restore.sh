#!/usr/bin/env bash
# Restore both databases from one backup-set directory. Application services
# are quiesced first so DROP DATABASE cannot race active connections.
set -euo pipefail

SET_DIR="${1:?usage: restore.sh <backup-set-directory>}"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
COMPOSE=(docker compose --project-directory "${REPO_DIR}" -f "${REPO_DIR}/docker-compose.yml")

[[ -f "${SET_DIR}/application.dump" ]] || { echo "missing application.dump" >&2; exit 1; }
[[ -f "${SET_DIR}/dagster.dump" ]] || { echo "missing dagster.dump" >&2; exit 1; }
[[ -f "${SET_DIR}/SHA256SUMS" ]] || { echo "missing SHA256SUMS" >&2; exit 1; }
(
	cd "${SET_DIR}"
	sha256sum --check SHA256SUMS
)

APP_DB="$("${COMPOSE[@]}" exec -T postgres sh -euc 'printf %s "$POSTGRES_DB"')"
DAGSTER_DB="$("${COMPOSE[@]}" exec -T postgres sh -euc 'printf %s "$DAGSTER_POSTGRES_DB"')"
echo "This DROPS and recreates '${APP_DB}' and '${DAGSTER_DB}'."
read -r -p "Type both names separated by one space to confirm: " CONFIRM
[[ "${CONFIRM}" == "${APP_DB} ${DAGSTER_DB}" ]] || { echo "aborted"; exit 1; }

SERVICES=(api review-bot dagster-code dagster-webserver dagster-daemon ops-monitor)
restart_services() {
	"${COMPOSE[@]}" up -d "${SERVICES[@]}"
}
trap restart_services EXIT
"${COMPOSE[@]}" stop "${SERVICES[@]}"

restore_database() {
	local database="$1"
	local dump="$2"
	"${COMPOSE[@]}" exec -T postgres sh -euc \
		'dropdb --force --if-exists --username "$POSTGRES_USER" "$1" && createdb --username "$POSTGRES_USER" "$1"' \
		sh "${database}"
	"${COMPOSE[@]}" exec -T postgres sh -euc \
		'pg_restore --no-owner --username "$POSTGRES_USER" --dbname "$1"' \
		sh "${database}" < "${dump}"
}

restore_database "${APP_DB}" "${SET_DIR}/application.dump"
restore_database "${DAGSTER_DB}" "${SET_DIR}/dagster.dump"

echo "restored application and Dagster databases from ${SET_DIR}"
echo "Qdrant is derived data: launch the embedding backfill to rebuild vectors."
