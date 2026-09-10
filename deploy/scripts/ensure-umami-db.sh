#!/usr/bin/env bash
# Create Umami's isolated database role and database on the shared Postgres
# instance. This is idempotent and also handles already-initialised volumes.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# Same reason as backup.sh: this must work from a bare SSH command or a make
# target, neither of which carries the deployment environment.
if [[ -f "${REPO_DIR}/.env" ]]; then
	set -a
	# shellcheck disable=SC1091
	source "${REPO_DIR}/.env"
	set +a
fi
COMPOSE=(docker compose --project-directory "${REPO_DIR}" -f "${REPO_DIR}/docker-compose.yml")

: "${UMAMI_DB_USER:?UMAMI_DB_USER is missing}"
: "${UMAMI_DB_NAME:?UMAMI_DB_NAME is missing}"
: "${UMAMI_DB_PASSWORD:?UMAMI_DB_PASSWORD is missing}"

# Escaped for psql's own `\set` syntax, where a value in single quotes takes
# backslash escapes. From there `:'name'` yields a properly quoted SQL literal
# and `format('%I'/'%L')` quotes again for the generated statement, so a
# password containing a quote is data rather than syntax.
psql_literal() {
	local value="${1//\\/\\\\}"
	printf '%s' "${value//\'/\\\'}"
}

# The whole script travels on stdin, so no credential appears in any process
# list -- neither the host's docker CLI arguments nor the container's.
{
	printf "\\\\set role '%s'\\n" "$(psql_literal "${UMAMI_DB_USER}")"
	printf "\\\\set pw '%s'\\n" "$(psql_literal "${UMAMI_DB_PASSWORD}")"
	printf "\\\\set db '%s'\\n" "$(psql_literal "${UMAMI_DB_NAME}")"
	cat <<'SQL'
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', :'role', :'pw')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'role')
\gexec
SELECT format('ALTER ROLE %I WITH LOGIN PASSWORD %L', :'role', :'pw')
\gexec
SELECT format('CREATE DATABASE %I OWNER %I', :'db', :'role')
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'db')
\gexec
SQL
} | "${COMPOSE[@]}" exec -T postgres sh -euc \
	'psql -q -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -f -'
