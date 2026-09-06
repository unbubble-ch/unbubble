#!/usr/bin/env bash
# Idempotently install the nightly backup under the deploy user's crontab.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TARGET="${REPO_DIR}/deploy/scripts/backup.sh"
LOG="${REPO_DIR}/backups/backup.log"
TMP="$(mktemp)"
trap 'rm -f "${TMP}"' EXIT

crontab -l 2>/dev/null | grep -v '# unbubble-backup$' > "${TMP}" || true
printf '17 2 * * * %q >> %q 2>&1 # unbubble-backup\n' "${TARGET}" "${LOG}" >> "${TMP}"
crontab "${TMP}"
echo "installed nightly backup cron for ${TARGET}"
