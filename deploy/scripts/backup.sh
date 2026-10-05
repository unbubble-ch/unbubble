#!/usr/bin/env bash
# Create one verified backup set containing the application and Dagster DBs.
# The rclone destination must be an encrypted (`crypt`) remote backed by
# Infomaniak Object Storage. Infomaniak's Swift-backed S3 compatibility does
# not provide bucket lifecycle/versioning semantics reliably, so retention is
# enforced explicitly below against this dedicated backup prefix.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# Cron has a minimal environment. Load the protected deployment file so backup
# destination and retention settings behave exactly like an interactive run.
if [[ -f "${REPO_DIR}/.env" ]]; then
	set -a
	# shellcheck disable=SC1091
	source "${REPO_DIR}/.env"
	set +a
fi
BACKUP_DIR="${UNBUBBLE_BACKUP_DIR:-${REPO_DIR}/backups}"
REMOTE="${UNBUBBLE_BACKUP_REMOTE:-unbubble-backup-crypt:unbubble-db}"
RETAIN_DAYS="${UNBUBBLE_BACKUP_RETAIN_DAYS:-14}"
# `rclone delete --min-age 0d` matches everything, so a retention of zero would
# empty the remote immediately after a successful upload and still report
# success. There is no "keep forever" value; refuse rather than interpret.
[[ "${RETAIN_DAYS}" =~ ^[1-9][0-9]*$ ]] || {
	echo "UNBUBBLE_BACKUP_RETAIN_DAYS must be a positive integer, got '${RETAIN_DAYS}'" >&2
	exit 1
}
# Local sets are staging copies of what is already verified offsite, so they
# are bounded by count rather than by age: every deploy takes a pre-migration
# backup, and a day with ten deploys left ten 1.2 GB sets on a 77 GB disk.
# A 14-day window over that filled it to 8 % free on 2026-10-05.
LOCAL_KEEP="${UNBUBBLE_BACKUP_LOCAL_KEEP:-3}"
[[ "${LOCAL_KEEP}" =~ ^[1-9][0-9]*$ ]] || {
	echo "UNBUBBLE_BACKUP_LOCAL_KEEP must be a positive integer, got '${LOCAL_KEEP}'" >&2
	exit 1
}
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
SET_DIR="${BACKUP_DIR}/${STAMP}"
COMPOSE=(docker compose --project-directory "${REPO_DIR}" -f "${REPO_DIR}/docker-compose.yml")

mkdir -p "${SET_DIR}"

verify_dump() {
	# A full read, not `pg_restore --list`. The TOC sits at the front of a
	# custom-format archive, so --list returns 0 on a dump truncated to a few
	# percent of its length -- and the checksum below is taken afterwards, so
	# it would certify the truncation rather than catch it. Decompressing every
	# block costs seconds and is the difference between "verified" meaning
	# something and meaning the header parsed.
	"${COMPOSE[@]}" exec -T postgres pg_restore -f /dev/null < "$1" >/dev/null
}

dump_database() {
	local database_env="$1"
	local target="$2"
	"${COMPOSE[@]}" exec -T postgres sh -euc \
		'database="$(printenv "$1")"; pg_dump --format=custom --no-owner --username "$POSTGRES_USER" "$database"' \
		sh "${database_env}" > "${target}"
	[[ -s "${target}" ]] || { echo "empty database dump: ${target}" >&2; return 1; }
	verify_dump "${target}"
}

dump_named_database() {
	local database="$1"
	local target="$2"
	"${COMPOSE[@]}" exec -T postgres pg_dump --format=custom --no-owner \
		--username "$POSTGRES_USER" "$database" > "${target}"
	[[ -s "${target}" ]] || { echo "empty database dump: ${target}" >&2; return 1; }
	verify_dump "${target}"
}

dump_database POSTGRES_DB "${SET_DIR}/application.dump"
dump_database DAGSTER_POSTGRES_DB "${SET_DIR}/dagster.dump"
dump_named_database "${UMAMI_DB_NAME:?UMAMI_DB_NAME is missing}" "${SET_DIR}/umami.dump"

(
	cd "${SET_DIR}"
	sha256sum application.dump dagster.dump umami.dump > SHA256SUMS
)

if ! command -v rclone >/dev/null 2>&1; then
	echo "rclone is required; refusing to report a local-only backup as successful" >&2
	exit 1
fi
REMOTE_NAME="${REMOTE%%:*}:"
if ! rclone listremotes | grep -Fx "${REMOTE_NAME}" >/dev/null; then
	echo "rclone remote ${REMOTE_NAME} is not configured" >&2
	exit 1
fi

rclone copy "${SET_DIR}" "${REMOTE}/${STAMP}" --checksum
# Infomaniak's S3 compatibility can be eventually consistent immediately after
# an upload and does not expose a common checksum hash. Retry a size-based check
# before declaring the backup failed; a missing object still fails the release.
verified=false
for _ in 1 2 3 4 5; do
	if rclone check "${SET_DIR}" "${REMOTE}/${STAMP}" --size-only --one-way; then
		verified=true
		break
	fi
	sleep 5
done
[[ "${verified}" == true ]] || { echo "remote backup verification failed: ${REMOTE}/${STAMP}" >&2; exit 1; }

# Remove only objects older than the retention window from the dedicated remote
# prefix. Every backup set is immutable and timestamped; this cannot touch the
# current set. The remote is deliberately a dedicated bucket/prefix.
rclone delete "${REMOTE}" --min-age "${RETAIN_DAYS}d" --fast-list
rclone rmdirs "${REMOTE}" --leave-root 2>/dev/null || true

# Local staging copies are recoverable from object storage. Remote pruning runs
# only after a verified upload; if the VPS is down, no new backup is produced
# and no remote data is deleted.
SIZE="$(du -sh "${SET_DIR}" | cut -f1)"
# Stamps sort chronologically, so the newest LOCAL_KEEP names survive.
find "${BACKUP_DIR}" -mindepth 1 -maxdepth 1 -type d -name '????????T??????Z' -printf '%f\n' |
	sort -r | tail -n "+$((LOCAL_KEEP + 1))" |
	while read -r old_set; do rm -rf -- "${BACKUP_DIR:?}/${old_set}"; done

# Last, so the marker the staleness alarm reads cannot outlive a failed prune.
touch "${BACKUP_DIR}/latest-success"
echo "verified backup ${STAMP}: ${SIZE}, remote ${REMOTE}/${STAMP}"
