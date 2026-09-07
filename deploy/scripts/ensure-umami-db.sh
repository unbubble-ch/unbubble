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
  'psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
    -v umami_user="$1" -v umami_password="$2" -v umami_db="$3" <<"SQL"
DO \$\$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'umami_user') THEN
    EXECUTE format('CREATE ROLE %I LOGIN PASSWORD %L', :'umami_user', :'umami_password');
  ELSE
    EXECUTE format('ALTER ROLE %I WITH LOGIN PASSWORD %L', :'umami_user', :'umami_password');
  END IF;
END
\$\$;
SELECT format('CREATE DATABASE %I OWNER %I', :'umami_db', :'umami_user')
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = :'umami_db')\gexec
SQL' \
  sh "${UMAMI_DB_USER}" "${UMAMI_DB_PASSWORD}" "${UMAMI_DB_NAME}"
