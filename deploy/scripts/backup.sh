#!/usr/bin/env bash
# Nightly pg_dump. Runs from day one, not "once there is data worth losing".
#
# Qdrant is intentionally not backed up: vectors are derived data and are
# rebuilt by a single Dagster backfill.
#
# Install on the server:
#   0 2 * * * /opt/perspekt/deploy/scripts/backup.sh >> /var/log/perspekt-backup.log 2>&1
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BACKUP_DIR="${PERSPEKT_BACKUP_DIR:-${REPO_DIR}/backups}"
RETAIN_DAYS="${PERSPEKT_BACKUP_RETAIN_DAYS:-14}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
TARGET="${BACKUP_DIR}/perspekt-${STAMP}.dump"

mkdir -p "${BACKUP_DIR}"

docker compose -f "${REPO_DIR}/docker-compose.yml" exec -T postgres \
	pg_dump --format=custom --no-owner --username "${POSTGRES_USER:-perspekt}" \
	"${POSTGRES_DB:-perspekt}" > "${TARGET}"

echo "wrote ${TARGET} ($(du -h "${TARGET}" | cut -f1))"

# Off-site copy. Configure an Infomaniak Object Storage profile in rclone as
# `perspekt-backup`; without it the dump stays local and this is a no-op.
if command -v rclone >/dev/null 2>&1 && rclone listremotes | grep -q '^perspekt-backup:'; then
	rclone copy "${TARGET}" perspekt-backup:perspekt-db/
	echo "copied ${TARGET} off-site"
else
	echo "WARNING: rclone remote 'perspekt-backup' not configured; backup is local only" >&2
fi

find "${BACKUP_DIR}" -name 'perspekt-*.dump' -mtime "+${RETAIN_DAYS}" -delete
