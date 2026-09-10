#!/usr/bin/env bash
# Configure the Infomaniak S3 remote and its encrypted rclone wrapper.
# Secrets are read from the protected deployment .env and never printed.
set -euo pipefail
umask 077

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# Same reason as backup.sh: this must work from a bare SSH command or a make
# target, neither of which carries the deployment environment.
if [[ -f "${REPO_DIR}/.env" ]]; then
	set -a
	# shellcheck disable=SC1091
	source "${REPO_DIR}/.env"
	set +a
fi

: "${UNBUBBLE_BACKUP_S3_ENDPOINT:?missing UNBUBBLE_BACKUP_S3_ENDPOINT}"
: "${UNBUBBLE_BACKUP_S3_BUCKET:?missing UNBUBBLE_BACKUP_S3_BUCKET}"
: "${UNBUBBLE_BACKUP_S3_REGION:?missing UNBUBBLE_BACKUP_S3_REGION}"
: "${UNBUBBLE_BACKUP_S3_ACCESS_KEY:?missing UNBUBBLE_BACKUP_S3_ACCESS_KEY}"
: "${UNBUBBLE_BACKUP_S3_SECRET_KEY:?missing UNBUBBLE_BACKUP_S3_SECRET_KEY}"
: "${UNBUBBLE_BACKUP_ENCRYPTION_PASSWORD:?missing UNBUBBLE_BACKUP_ENCRYPTION_PASSWORD}"

command -v rclone >/dev/null || { echo "rclone is required" >&2; exit 1; }

S3_REMOTE="unbubble-backup-s3"
CRYPT_REMOTE="unbubble-backup-crypt"

# The S3 secret never becomes a process argument: rclone reads
# RCLONE_CONFIG_<REMOTE>_<KEY> from the environment. This field is stored
# plainly in rclone.conf, so no obscuring question arises, and a wrong value
# fails loudly at the `lsd` check below rather than corrupting anything.
export RCLONE_CONFIG_UNBUBBLE_BACKUP_S3_SECRET_ACCESS_KEY="${UNBUBBLE_BACKUP_S3_SECRET_KEY}"

S3_ARGS=(
	provider=Other
	access_key_id="${UNBUBBLE_BACKUP_S3_ACCESS_KEY}"
	endpoint="${UNBUBBLE_BACKUP_S3_ENDPOINT}"
	region="${UNBUBBLE_BACKUP_S3_REGION}"
	force_path_style=true
)

if rclone listremotes | grep -Fx "${S3_REMOTE}:" >/dev/null; then
	rclone config update "${S3_REMOTE}" s3 "${S3_ARGS[@]}" >/dev/null
else
	rclone config create "${S3_REMOTE}" s3 "${S3_ARGS[@]}" >/dev/null
fi

# rclone crypt's second password is a salt. Derive it deterministically so a
# repeat deployment produces the same configuration without storing another
# secret. The primary password remains the only recovery secret.
PASSWORD2="$(printf '%s' "${UNBUBBLE_BACKUP_ENCRYPTION_PASSWORD}/rclone-crypt-salt" | sha256sum | cut -d' ' -f1)"
# The crypt passwords stay as arguments, deliberately. Moving them to
# RCLONE_CONFIG_*_PASSWORD would need certainty about whether rclone expects
# the obscured or the plain form there, and guessing wrong re-keys the remote:
# every existing backup becomes undecryptable, silently, and the canary below
# is the only thing that would notice. Not worth trading a brief `ps` exposure
# on a single-tenant host for that.
CRYPT_ARGS=(
	remote="${S3_REMOTE}:${UNBUBBLE_BACKUP_S3_BUCKET}"
	filename_encryption=standard
	directory_name_encryption=true
	password="${UNBUBBLE_BACKUP_ENCRYPTION_PASSWORD}"
	password2="${PASSWORD2}"
)

if rclone listremotes | grep -Fx "${CRYPT_REMOTE}:" >/dev/null; then
	rclone config update "${CRYPT_REMOTE}" crypt "${CRYPT_ARGS[@]}" >/dev/null
else
	rclone config create "${CRYPT_REMOTE}" crypt "${CRYPT_ARGS[@]}" >/dev/null
fi

# Verify the endpoint and credentials by listing the dedicated bucket. Keep the
# output quiet: object names and credential diagnostics are not deployment logs.
rclone lsd "${S3_REMOTE}:${UNBUBBLE_BACKUP_S3_BUCKET}" >/dev/null
rclone lsd "${CRYPT_REMOTE}:" >/dev/null

# A changed encryption password does not fail: rclone happily re-keys, and
# every object written under the old one becomes undecryptable -- and, with
# directory_name_encryption, largely invisible, so retention never prunes it
# either. The first evidence would otherwise be a failed restore during an
# incident. This canary is written once and read back on every release.
CANARY="unbubble-crypt-canary"
if rclone lsf "${CRYPT_REMOTE}:" 2>/dev/null | grep -Fxq "${CANARY}"; then
	rclone cat "${CRYPT_REMOTE}:${CANARY}" 2>/dev/null | grep -Fxq "${CANARY}" || {
		echo "the encryption password no longer decrypts existing backups." >&2
		echo "Every set already in ${CRYPT_REMOTE} was written under a different" >&2
		echo "password. Restore it, or start a new remote deliberately." >&2
		exit 1
	}
else
	printf '%s\n' "${CANARY}" | rclone rcat "${CRYPT_REMOTE}:${CANARY}"
fi

echo "configured and verified ${CRYPT_REMOTE}"
