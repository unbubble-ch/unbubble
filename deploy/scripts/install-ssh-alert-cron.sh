#!/usr/bin/env bash
# Idempotently install the SSH login alert under the deploy user's crontab.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TARGET="${REPO_DIR}/deploy/scripts/ssh-login-alert.sh"
LOG="${REPO_DIR}/backups/ssh-login-alert.log"
TMP="$(mktemp)"
trap 'rm -f "${TMP}"' EXIT

crontab -l 2>/dev/null | grep -v '# unbubble-ssh-alert$' > "${TMP}" || true
printf '*/5 * * * * %q >> %q 2>&1 # unbubble-ssh-alert\n' "${TARGET}" "${LOG}" >> "${TMP}"
crontab "${TMP}"
echo "installed SSH login alert cron for ${TARGET}"
