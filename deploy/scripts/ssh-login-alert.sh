#!/usr/bin/env bash
# Tell the operator on Telegram when SSH access to this host looks different
# from what it normally is. Runs from cron on the host, not in a container: the
# SSH journal and authorized_keys belong to the host, and an attacker who got
# into a container should not be able to silence the alarm by owning it.
#
# Two signals, both quiet in normal use:
#   * a key in authorized_keys that was not there on the previous run, and
#   * a human key logging in from an address it has not used before.
# Logins by the CI deploy key are not reported: GitHub's runners come from a
# different address on every release, so an address check on that key would ping
# at every deploy and be muted within a week. The cost is that a stolen CI key
# is not caught here; it is covered by keeping that key's only use the deploy.
#
# State lives under $STATE_DIR. The first run records what is already true and
# says nothing, so installing this does not announce the existing keys and
# addresses. `--reset` accepts the current keys as the new baseline, for a
# deliberate key rotation.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# Cron has a minimal environment; read the token the same way backup.sh does.
if [[ -f "${REPO_DIR}/.env" ]]; then
	set -a
	# shellcheck disable=SC1091
	source "${REPO_DIR}/.env"
	set +a
fi
STATE_DIR="${UNBUBBLE_SSH_ALERT_STATE:-${HOME}/.local/state/unbubble-ssh-alert}"
AUTHORIZED_KEYS="${UNBUBBLE_AUTHORIZED_KEYS:-${HOME}/.ssh/authorized_keys}"
CI_KEY_COMMENT_PREFIX="github-actions"
KNOWN_KEYS="${STATE_DIR}/known-keys"
SEEN_ADDRESSES="${STATE_DIR}/seen-addresses"
CURSOR="${STATE_DIR}/journal-cursor"
HOST="$(hostname)"

mkdir -p "${STATE_DIR}"

# An alerter with no way to alert must not run quietly (see health alerter).
[[ -n "${UNBUBBLE_TELEGRAM_BOT_TOKEN:-}" && -n "${UNBUBBLE_TELEGRAM_ALLOWED_CHAT_IDS:-}" ]] || {
	echo "ssh-login-alert: UNBUBBLE_TELEGRAM_BOT_TOKEN and UNBUBBLE_TELEGRAM_ALLOWED_CHAT_IDS are required" >&2
	exit 1
}

notify() {
	local chat
	IFS=',' read -ra chats <<<"${UNBUBBLE_TELEGRAM_ALLOWED_CHAT_IDS}"
	for chat in "${chats[@]}"; do
		chat="${chat//[[:space:]]/}"
		[[ -n "${chat}" ]] || continue
		# The token sits in the URL, so keep curl's own error text and the URL
		# out of the cron log: -f makes a refusal exit non-zero without a body.
		curl -fsS --max-time 20 \
			"https://api.telegram.org/bot${UNBUBBLE_TELEGRAM_BOT_TOKEN}/sendMessage" \
			--data-urlencode "chat_id=${chat}" --data-urlencode "text=$1" >/dev/null 2>&1 || {
			echo "ssh-login-alert: Telegram refused or could not be reached; will retry next run" >&2
			return 1
		}
	done
}

# "<fingerprint> <comment>" per authorized key, one line each.
current_keys() {
	ssh-keygen -lf "${AUTHORIZED_KEYS}" | awk '{c=$3; for(i=4;i<NF;i++)c=c" "$i; print $2, c}' | sort -u
}

if [[ "${1:-}" == "--reset" ]]; then
	current_keys >"${KNOWN_KEYS}"
	echo "ssh-login-alert: baseline reset to $(wc -l <"${KNOWN_KEYS}") key(s)"
	exit 0
fi

first_run=0
[[ -f "${KNOWN_KEYS}" ]] || first_run=1
touch "${SEEN_ADDRESSES}"

# --- keys --------------------------------------------------------------------
current_keys >"${STATE_DIR}/keys.now"
if ((first_run)); then
	cp "${STATE_DIR}/keys.now" "${KNOWN_KEYS}"
else
	added="$(awk 'NR==FNR{known[$1]=1; next} !($1 in known)' "${KNOWN_KEYS}" "${STATE_DIR}/keys.now")"
	if [[ -n "${added}" ]]; then
		notify "unbubble SSH (${HOST}): a new key is in authorized_keys.
${added}
If you did not add it, treat the server as compromised: remove it, rotate the admin key, and look at the login history. After a deliberate change run ssh-login-alert.sh --reset." && cp "${STATE_DIR}/keys.now" "${KNOWN_KEYS}"
	fi
fi

# --- logins ------------------------------------------------------------------
# journalctl's cursor file resumes after the last entry read. Work on a copy so
# a failed notification leaves the cursor where it was and the login is
# reported on the next run instead of being lost.
cp -f "${CURSOR}" "${CURSOR}.next" 2>/dev/null || rm -f "${CURSOR}.next"
logins="$(journalctl -u ssh -o short-iso --no-pager -q --cursor-file="${CURSOR}.next" 2>/dev/null |
	grep 'Accepted publickey' || true)"

failed=0
# 2026-10-23T12:00:27+0200 host sshd[1]: Accepted publickey for ubuntu from
# 203.0.113.9 port 5222 ssh2: ED25519 SHA256:...
while read -r when _ _ _ _ _ user _ address _ _ _ _ fingerprint; do
	[[ -n "${fingerprint:-}" ]] || continue
	comment="$(awk -v f="${fingerprint}" '$1==f{$1=""; sub(/^ /,""); print; exit}' "${STATE_DIR}/keys.now")"
	[[ "${comment}" == "${CI_KEY_COMMENT_PREFIX}"* ]] && continue
	pair="${fingerprint} ${address}"
	grep -qxF "${pair}" "${SEEN_ADDRESSES}" && continue
	if ! ((first_run)); then
		notify "unbubble SSH (${HOST}): login as ${user} with key '${comment:-unknown}' from an address that key has not used before: ${address} (${when}).
If that is you at a new place, ignore this. If not, replace the key now." || {
			failed=1
			continue
		}
	fi
	echo "${pair}" >>"${SEEN_ADDRESSES}"
done <<<"${logins}"

((failed)) && exit 1
mv -f "${CURSOR}.next" "${CURSOR}" 2>/dev/null || true
exit 0
