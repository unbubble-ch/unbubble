#!/usr/bin/env bash
# Apply the findings this project has read and decided not to follow.
#
# These cannot live in sonar-project.properties. Recent SonarQube ignores
# `sonar.issue.ignore.*` sent by the scanner and reads it only from the server's
# own settings, so a file the scanner passes is silently dropped -- which is
# worse than not writing one, because it looks like the decision was recorded.
#
# So the decisions live in `exceptions.json`, which is reviewable in a pull
# request like anything else, and this pushes them into whichever server you
# are pointing at. Run by `make sonar-up`; safe to re-run, it replaces the set
# rather than appending to it.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
HOST="${SONAR_HOST_URL:-http://localhost:${SONAR_PORT:-9001}}"
PASSWORD_FILE="$ROOT/.sonar/admin-password"
PROJECT="${SONAR_PROJECT_KEY:-unbubble}"

if [ ! -f "$PASSWORD_FILE" ]; then
    echo "No admin password at .sonar/admin-password. Run: make sonar-up" >&2
    exit 1
fi

# An analysis token cannot write project settings, so this uses the admin
# credentials the bootstrap generated rather than the scanner's token.
args=(-sS -o /dev/null -w '%{http_code}' -u "admin:$(cat "$PASSWORD_FILE")"
      -X POST "$HOST/api/settings/set"
      --data-urlencode "component=$PROJECT"
      --data-urlencode "key=sonar.issue.ignore.multicriteria")

while IFS= read -r entry; do
    args+=(--data-urlencode "fieldValues=$entry")
done < <(jq -c '.[] | {ruleKey, resourceKey}' "$ROOT/deploy/sonarqube/exceptions.json")

code="$(curl "${args[@]}")"
if [ "$code" != "204" ]; then
    echo "SonarQube refused the exception list (HTTP $code)" >&2
    exit 1
fi

echo "applied $(jq length "$ROOT/deploy/sonarqube/exceptions.json") documented exceptions"
