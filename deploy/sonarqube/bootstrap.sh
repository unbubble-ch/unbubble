#!/usr/bin/env bash
# Bring a freshly started SonarQube to the point where `make sonar` works:
# an admin password that is not the shipped default, a project to report
# against, and an analysis token on disk.
#
# Idempotent. Running it against an already-bootstrapped instance rotates the
# analysis token and leaves everything else alone.
set -euo pipefail

HOST="${SONAR_HOST_URL:-http://localhost:${SONAR_PORT:-9001}}"
PROJECT_KEY="${SONAR_PROJECT_KEY:-unbubble}"
PROJECT_NAME="${SONAR_PROJECT_NAME:-unbubble.ch}"
TOKEN_NAME="${SONAR_TOKEN_NAME:-local-scanner}"

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
STATE="$ROOT/.sonar"
PASSWORD_FILE="$STATE/admin-password"
TOKEN_FILE="$STATE/token"

mkdir -p "$STATE"

# --- wait for the server ----------------------------------------------------
# The port answers long before the compute engine does, and an analysis
# submitted in between is accepted and then never processed.
printf 'waiting for %s ' "$HOST"
for _ in $(seq 1 120); do
    status="$(curl -sf "$HOST/api/system/status" 2>/dev/null | jq -r '.status // empty' || true)"
    if [ "$status" = "UP" ]; then
        echo " up"
        break
    fi
    printf '.'
    sleep 5
done
if [ "${status:-}" != "UP" ]; then
    echo
    echo "SonarQube did not reach UP. Last status: ${status:-unreachable}" >&2
    echo "Logs: make sonar-logs" >&2
    exit 1
fi

# --- admin password ---------------------------------------------------------
# SonarQube ships with admin/admin and refuses to do anything useful until it
# is changed. The replacement is generated here and kept in a gitignored file
# rather than written into the repo: a checked-in default password would be a
# password this project published, however local the instance.
if [ -f "$PASSWORD_FILE" ]; then
    ADMIN_PASSWORD="$(cat "$PASSWORD_FILE")"
    if ! curl -sf -u "admin:$ADMIN_PASSWORD" "$HOST/api/authentication/validate" | jq -e '.valid' >/dev/null; then
        echo "The password in $PASSWORD_FILE is not accepted by $HOST." >&2
        echo "If this instance predates that file, reset it with: make sonar-reset" >&2
        exit 1
    fi
else
    # Read a fixed slice of /dev/urandom and filter it, rather than filtering
    # the endless stream and cutting the result short: `head -c` would exit
    # first, SIGPIPE the `tr` upstream of it, and `set -o pipefail` would turn
    # that into an abort two lines before the password is ever used.
    #
    # The `aA1_` prefix is not decoration. SonarQube enforces upper, lower,
    # digit and special character, and rejects a purely alphanumeric password
    # however long it is -- with a 400 that reads exactly like a wrong
    # password, which is how this cost an hour the first time.
    ADMIN_PASSWORD="aA1_$(LC_ALL=C tr -dc 'A-Za-z0-9' < <(head -c 4096 /dev/urandom) | cut -c1-28)"
    response="$(curl -s -u admin:admin -X POST "$HOST/api/users/change_password" \
        --data-urlencode "login=admin" \
        --data-urlencode "previousPassword=admin" \
        --data-urlencode "password=$ADMIN_PASSWORD" \
        -w '\n%{http_code}')"
    code="$(tail -n1 <<<"$response")"
    if [ "$code" != "204" ]; then
        # Print what the server said. "Wrong password" and "password policy"
        # are the same HTTP status here and lead to opposite fixes.
        echo "Could not change the admin password (HTTP $code), and no" >&2
        echo "$PASSWORD_FILE exists." >&2
        sed '$d' <<<"$response" | sed 's/^/  /' >&2
        echo "If this instance was set up before, write its password to that" >&2
        echo "file; otherwise start over with: make sonar-reset" >&2
        exit 1
    fi
    umask 077
    printf '%s' "$ADMIN_PASSWORD" > "$PASSWORD_FILE"
    echo "admin password generated -> .sonar/admin-password"
fi

AUTH=(-u "admin:$ADMIN_PASSWORD")

# --- project ----------------------------------------------------------------
if curl -sf "${AUTH[@]}" "$HOST/api/projects/search?projects=$PROJECT_KEY" \
    | jq -e --arg k "$PROJECT_KEY" '.components[]? | select(.key == $k)' >/dev/null; then
    echo "project $PROJECT_KEY exists"
else
    curl -sf "${AUTH[@]}" -X POST "$HOST/api/projects/create" \
        --data-urlencode "project=$PROJECT_KEY" \
        --data-urlencode "name=$PROJECT_NAME" >/dev/null
    echo "project $PROJECT_KEY created"
fi

# --- analysis token ---------------------------------------------------------
# Scoped to this project rather than global: it is passed to a container that
# mounts the whole working tree, so the blast radius of it leaking is worth
# keeping to one project. A token's value is shown once, at creation, so
# rotating is the only way to end up holding one.
curl -sf "${AUTH[@]}" -X POST "$HOST/api/user_tokens/revoke" \
    --data-urlencode "name=$TOKEN_NAME" >/dev/null || true

TOKEN="$(curl -sf "${AUTH[@]}" -X POST "$HOST/api/user_tokens/generate" \
    --data-urlencode "name=$TOKEN_NAME" \
    --data-urlencode "type=PROJECT_ANALYSIS_TOKEN" \
    --data-urlencode "projectKey=$PROJECT_KEY" | jq -r '.token')"

if [ -z "$TOKEN" ] || [ "$TOKEN" = "null" ]; then
    echo "Token generation returned nothing." >&2
    exit 1
fi

umask 077
printf '%s' "$TOKEN" > "$TOKEN_FILE"

VERSION="$(curl -sf "$HOST/api/server/version" || echo unknown)"
echo
echo "SonarQube $VERSION ready at $HOST"
echo "  user      admin"
echo "  password  .sonar/admin-password"
echo "  token     .sonar/token (project analysis, $PROJECT_KEY)"
echo
echo "Next: make sonar"
