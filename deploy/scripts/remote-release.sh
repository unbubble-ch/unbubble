#!/usr/bin/env bash
# Prepare /opt/unbubble for one release, then hand over to deploy-release.sh.
#
# Piped to `bash -s` over the deployment SSH channel by
# .github/workflows/release.yml, which prepends GHCR_USERNAME, GHCR_READ_TOKEN
# and GIT_SHA as assignments. Sending the token through the pipe keeps it out
# of the remote process list, where an argument would sit for the whole run.
#
# The copy that executes always belongs to the commit being deployed, not to
# whatever the VPS happens to have checked out.
set -euo pipefail

: "${GHCR_USERNAME:?}" "${GHCR_READ_TOKEN:?}" "${GIT_SHA:?}"
[[ "${GIT_SHA}" =~ ^[0-9a-f]{40}$ ]] || { echo "invalid commit SHA: ${GIT_SHA}" >&2; exit 1; }

printf '%s' "${GHCR_READ_TOKEN}" |
	docker login ghcr.io --username "${GHCR_USERNAME}" --password-stdin >/dev/null
trap 'docker logout ghcr.io >/dev/null 2>&1 || true' EXIT

cd /opt/unbubble
if [ ! -d .git ]; then git init -q; fi
# Bootstrap may have left an unpacked source tree here. Secrets and backup
# state are exempt because they exist only on the VPS.
git clean -fd -e .env -e backups -e unbubble.bundle
# An interrupted or manual release can leave tracked files modified, and a
# deployment must not depend on whatever state the last one left behind. The
# guard is for the first release onto a freshly provisioned box, where the
# repository has no commit yet and a bare reset aborts the whole script.
if git rev-parse --verify -q HEAD >/dev/null; then
	git reset --hard HEAD
fi
git fetch --no-tags ./unbubble.bundle "${GIT_SHA}"
git checkout --detach "${GIT_SHA}"
rm -f ./unbubble.bundle

# This script arrives on stdin, so the child is denied it: anything that read
# from stdin would swallow the commands still to come.
./deploy/scripts/deploy-release.sh "${GIT_SHA}" </dev/null
