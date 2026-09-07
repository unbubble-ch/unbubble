#!/usr/bin/env bash
# Configure the Infomaniak S3 remote and its encrypted rclone wrapper.
# Secrets are read from the protected deployment .env and never printed.
set -euo pipefail
umask 077

: "${UNBUBBLE_BACKUP_S3_ENDPOINT:?missing UNBUBBLE_BACKUP_S3_ENDPOINT}"
: "${UNBUBBLE_BACKUP_S3_BUCKET:?missing UNBUBBLE_BACKUP_S3_BUCKET}"
: "${UNBUBBLE_BACKUP_S3_REGION:?missing UNBUBBLE_BACKUP_S3_REGION}"
: "${UNBUBBLE_BACKUP_S3_ACCESS_KEY:?missing UNBUBBLE_BACKUP_S3_ACCESS_KEY}"
: "${UNBUBBLE_BACKUP_S3_SECRET_KEY:?missing UNBUBBLE_BACKUP_S3_SECRET_KEY}"
: "${UNBUBBLE_BACKUP_ENCRYPTION_PASSWORD:?missing UNBUBBLE_BACKUP_ENCRYPTION_PASSWORD}"

command -v rclone >/dev/null || { echo "rclone is required" >&2; exit 1; }

S3_REMOTE="unbubble-backup-s3"
CRYPT_REMOTE="unbubble-backup-crypt"

S3_ARGS=(
	provider=Other
	access_key_id="${UNBUBBLE_BACKUP_S3_ACCESS_KEY}"
	secret_access_key="${UNBUBBLE_BACKUP_S3_SECRET_KEY}"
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
echo "configured and verified ${CRYPT_REMOTE}"
