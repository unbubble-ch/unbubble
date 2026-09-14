#!/usr/bin/env bash
# Copy the production application database (and, on request, its vectors) into
# the local development stack.
#
# The pipeline's expensive state is the reranker's pair cache, the embeddings
# and a week of crawled text. Rebuilding that on a laptop to reproduce one
# production defect costs hours of model calls and re-fetches every publisher
# we crawl a second time for nothing. Copying the state costs a minute. So this
# is how a developer gets a realistic corpus: not by running the pipeline from
# an empty database, but by taking the one that already exists.
#
# Only the application database moves. Dagster's run history and Umami's
# analytics are production's business, and neither is needed to run an asset
# or the API locally.
#
#   PROD_HOST=... PROD_USER=... PROD_DIR=... PROD_SSH_KEY=... \
#       deploy/scripts/sync-prod-db.sh [--with-vectors]
#
# `make sync-prod-db` supplies the variables from `.make.local` and migrates
# the copy afterwards, so a checkout that is ahead of production runs against
# its own schema.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
WITH_VECTORS=false
for arg in "$@"; do
	case "${arg}" in
	--with-vectors) WITH_VECTORS=true ;;
	*) echo "unknown argument: ${arg}" >&2; exit 2 ;;
	esac
done

: "${PROD_HOST:?PROD_HOST is not set; put it in .make.local or run make sync-prod-db}"
PROD_USER="${PROD_USER:-ubuntu}"
PROD_DIR="${PROD_DIR:-/opt/unbubble}"
PROD_SSH_KEY="${PROD_SSH_KEY:-${HOME}/.ssh/unbubble-prod}"
SSH=(ssh -i "${PROD_SSH_KEY}" -o BatchMode=yes -o StrictHostKeyChecking=yes "${PROD_USER}@${PROD_HOST}")
REMOTE_COMPOSE="cd ${PROD_DIR} && docker compose --env-file .env -f docker-compose.yml"

if [[ -f "${REPO_DIR}/.env" ]]; then
	set -a
	# shellcheck disable=SC1091
	source "${REPO_DIR}/.env"
	set +a
fi
# This script drops a database. It must only ever be the laptop's. The
# production checkout marks itself, and a checkout living where production
# lives is production whatever its .env says.
if [[ "${UNBUBBLE_ENVIRONMENT:-local}" != "local" || "${REPO_DIR}" == "${PROD_DIR}" ]]; then
	echo "refusing: this checkout is not a local development environment" >&2
	exit 1
fi

# Infrastructure only, the same shape as `make up`: the application services
# are run from the host here, and the ones that might be running in
# containers are stopped below before the database goes away under them.
COMPOSE=(docker compose --project-directory "${REPO_DIR}" -f "${REPO_DIR}/docker-compose.yml" -f "${REPO_DIR}/docker-compose.dev.yml")
COLLECTION="${UNBUBBLE_QDRANT_COLLECTION:-articles}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
SET_DIR="${REPO_DIR}/backups/prod-sync/${STAMP}"
mkdir -p "${SET_DIR}"

echo "1/4 dumping production application database from ${PROD_HOST}"
"${SSH[@]}" "${REMOTE_COMPOSE} exec -T postgres sh -euc 'pg_dump --format=custom --no-owner --username \"\$POSTGRES_USER\" \"\$POSTGRES_DB\"'" \
	> "${SET_DIR}/application.dump"
[[ -s "${SET_DIR}/application.dump" ]] || { echo "empty dump" >&2; exit 1; }

echo "2/4 starting local Postgres and Qdrant"
"${COMPOSE[@]}" up -d postgres qdrant >/dev/null
for _ in $(seq 1 30); do
	if "${COMPOSE[@]}" exec -T postgres pg_isready -q -U "${POSTGRES_USER:-unbubble}" 2>/dev/null; then
		break
	fi
	sleep 1
done
"${COMPOSE[@]}" exec -T postgres pg_isready -q -U "${POSTGRES_USER:-unbubble}" \
	|| { echo "local postgres did not become ready" >&2; exit 1; }

# A full read rather than `--list`, for the reason backup.sh gives: the table
# of contents sits at the front of a custom archive and parses fine on a dump
# truncated at three percent.
"${COMPOSE[@]}" exec -T postgres pg_restore -f /dev/null < "${SET_DIR}/application.dump" >/dev/null
echo "    dump verified: $(du -h "${SET_DIR}/application.dump" | cut -f1)"

echo "3/4 replacing the local application database"
# Anything connected holds the drop. Containerised app services are stopped;
# host processes (make api, make dagster) lose their connection and reconnect.
"${COMPOSE[@]}" stop api web dagster-code dagster-webserver dagster-daemon review-bot ops-monitor umami >/dev/null 2>&1 || true
LOCAL_DB="$("${COMPOSE[@]}" exec -T postgres sh -euc 'printf %s "$POSTGRES_DB"')"
"${COMPOSE[@]}" exec -T postgres sh -euc '
	psql --username "$POSTGRES_USER" --dbname postgres --quiet \
		--command "select pg_terminate_backend(pid) from pg_stat_activity where datname = '"'"'$POSTGRES_DB'"'"' and pid <> pg_backend_pid();" >/dev/null
	dropdb --force --if-exists --username "$POSTGRES_USER" "$POSTGRES_DB"
	createdb --username "$POSTGRES_USER" "$POSTGRES_DB"'
# Single transaction with exit-on-error, as restore.sh does: a failed load
# leaves an obviously empty database rather than one that looks like data.
"${COMPOSE[@]}" exec -T postgres sh -euc \
	'pg_restore --no-owner --single-transaction --exit-on-error --username "$POSTGRES_USER" --dbname "$POSTGRES_DB"' \
	< "${SET_DIR}/application.dump"
echo "    ${LOCAL_DB} now holds production as of ${STAMP}"

if [[ "${WITH_VECTORS}" == true ]]; then
	echo "4/4 copying the Qdrant collection '${COLLECTION}'"
	# Qdrant's own snapshot format, created through the pipeline container
	# because the Qdrant image ships no HTTP client and its port is not
	# published. The snapshot is removed from production again afterwards.
	SNAPSHOT="$("${SSH[@]}" "${REMOTE_COMPOSE} exec -T dagster-code uv run --no-sync python -c \"
import httpx
r = httpx.post('http://qdrant:6333/collections/${COLLECTION}/snapshots', timeout=600)
r.raise_for_status()
print(r.json()['result']['name'])
\"" | tail -1)"
	[[ -n "${SNAPSHOT}" ]] || { echo "no snapshot name returned" >&2; exit 1; }
	"${SSH[@]}" "docker cp \$(cd ${PROD_DIR} && docker compose --env-file .env -f docker-compose.yml ps -q qdrant):/qdrant/snapshots/${COLLECTION}/${SNAPSHOT} /tmp/${SNAPSHOT}"
	scp -q -i "${PROD_SSH_KEY}" -o BatchMode=yes -o StrictHostKeyChecking=yes \
		"${PROD_USER}@${PROD_HOST}:/tmp/${SNAPSHOT}" "${SET_DIR}/${SNAPSHOT}"
	"${SSH[@]}" "rm -f /tmp/${SNAPSHOT}; ${REMOTE_COMPOSE} exec -T dagster-code uv run --no-sync python -c \"
import httpx
httpx.delete('http://qdrant:6333/collections/${COLLECTION}/snapshots/${SNAPSHOT}', timeout=120).raise_for_status()
\"" >/dev/null
	curl -fsS -X POST "http://127.0.0.1:6333/collections/${COLLECTION}/snapshots/upload?priority=snapshot" \
		-F "snapshot=@${SET_DIR}/${SNAPSHOT}" >/dev/null
	echo "    $(du -h "${SET_DIR}/${SNAPSHOT}" | cut -f1) of vectors restored into the local Qdrant"
else
	echo "4/4 vectors not copied (pass --with-vectors); Qdrant is derived data and the embed asset rebuilds it"
fi

# Keep the last three sets so a bad sync can be undone without another dump.
ls -1d "${REPO_DIR}"/backups/prod-sync/*/ 2>/dev/null | sort | head -n -3 | xargs -r rm -rf
echo "done; the dump is in ${SET_DIR}"
