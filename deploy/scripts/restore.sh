#!/usr/bin/env bash
# Restore a dump. Phase 6 requires this to be rehearsed on a scratch VPS and
# the runbook written down: a backup nobody has restored is a hypothesis.
#
#   ./deploy/scripts/restore.sh backups/perspekt-20260818T020000Z.dump
set -euo pipefail

DUMP="${1:?usage: restore.sh <dump-file>}"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

echo "This DROPS and recreates the '${POSTGRES_DB:-perspekt}' database."
read -r -p "Type the database name to confirm: " CONFIRM
[[ "${CONFIRM}" == "${POSTGRES_DB:-perspekt}" ]] || { echo "aborted"; exit 1; }

docker compose -f "${REPO_DIR}/docker-compose.yml" exec -T postgres \
	psql --username "${POSTGRES_USER:-perspekt}" --dbname postgres \
	-c "DROP DATABASE IF EXISTS \"${POSTGRES_DB:-perspekt}\";" \
	-c "CREATE DATABASE \"${POSTGRES_DB:-perspekt}\";"

docker compose -f "${REPO_DIR}/docker-compose.yml" exec -T postgres \
	pg_restore --no-owner --username "${POSTGRES_USER:-perspekt}" \
	--dbname "${POSTGRES_DB:-perspekt}" < "${DUMP}"

echo "restored ${DUMP}"
echo "Qdrant is NOT restored: re-run the embed asset to rebuild the vectors."
