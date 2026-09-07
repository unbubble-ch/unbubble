#!/usr/bin/env bash
# Create Umami's isolated database role and database on the shared Postgres
# instance. This is idempotent and also handles already-initialised volumes.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
COMPOSE=(docker compose --project-directory "${REPO_DIR}" -f "${REPO_DIR}/docker-compose.yml")

: "${UMAMI_DB_USER:?UMAMI_DB_USER is missing}"
: "${UMAMI_DB_NAME:?UMAMI_DB_NAME is missing}"
: "${UMAMI_DB_PASSWORD:?UMAMI_DB_PASSWORD is missing}"

"${COMPOSE[@]}" exec -T postgres sh -euc \
  'if ! psql -At --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
      -c "SELECT 1 FROM pg_roles WHERE rolname = '\''$1'\''" | grep -qx 1; then
     psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
       -c "CREATE ROLE \"$1\" LOGIN PASSWORD '\''$2'\''";
   else
     psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
       -c "ALTER ROLE \"$1\" WITH LOGIN PASSWORD '\''$2'\''";
   fi
   if ! psql -At --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
      -c "SELECT 1 FROM pg_database WHERE datname = '\''$3'\''" | grep -qx 1; then
     createdb --username "$POSTGRES_USER" --owner "$1" "$3";
   fi' \
  sh "${UMAMI_DB_USER}" "${UMAMI_DB_PASSWORD}" "${UMAMI_DB_NAME}"
