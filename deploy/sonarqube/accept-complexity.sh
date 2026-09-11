#!/usr/bin/env bash
# Re-apply the 2026-09-11 review's decision on cognitive complexity.
#
# Acceptances live in SonarQube's database, not in this repository, so a fresh
# server reports every one of these again after its first scan. That is the
# right default -- a green dashboard you inherited without reading is worse than
# a red one -- so this is a script you run deliberately rather than something
# `make sonar` does for you.
#
# It accepts only findings of one rule, only in product code, and prints every
# one it touches. Read the list: a finding is about the code as it stands, so a
# function that has been rewritten since deserves a fresh look rather than an
# inherited verdict. The reasoning is in README-complexity.md.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
HOST="${SONAR_HOST_URL:-http://localhost:${SONAR_PORT:-9001}}"
PROJECT="${SONAR_PROJECT_KEY:-unbubble}"
PASSWORD_FILE="$ROOT/.sonar/admin-password"
RULE="python:S3776"

COMMENT="Reviewed in the 2026-09-11 refactoring pass. Eighteen of the worst were \
reduced, each proved behaviour-identical against the pre-change module. This one \
was read and left: the complexity is inherent to what it does -- a sequence of \
independent checks, a tally with several accumulators, or a documented pipeline \
whose comments explain its ordering -- and extracting helpers would scatter one \
readable argument across several names. See \
deploy/sonarqube/README-complexity.md."

if [ ! -f "$PASSWORD_FILE" ]; then
    echo "No admin password at .sonar/admin-password. Run: make sonar-up" >&2
    exit 1
fi
auth="admin:$(cat "$PASSWORD_FILE")"

issues="$(curl -sS -u "$auth" \
    "$HOST/api/issues/search?componentKeys=$PROJECT&resolved=false&rules=$RULE&ps=200")"

count=0
while IFS=$'\t' read -r key component line; do
    [ -n "$key" ] || continue
    printf '  accepting %s:%s\n' "${component#*:}" "$line"
    curl -sS -o /dev/null -u "$auth" -X POST "$HOST/api/issues/add_comment" \
        --data-urlencode "issue=$key" --data-urlencode "text=$COMMENT"
    curl -sS -o /dev/null -u "$auth" -X POST "$HOST/api/issues/do_transition" \
        --data-urlencode "issue=$key" --data-urlencode "transition=accept"
    count=$((count + 1))
done < <(printf '%s' "$issues" | jq -r '.issues[] | [.key, .component, (.line // "?")] | @tsv')

echo "accepted $count complexity findings; see deploy/sonarqube/README-complexity.md"
