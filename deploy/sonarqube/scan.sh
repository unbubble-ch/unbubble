#!/usr/bin/env bash
# Analyse the working tree against the local SonarQube.
#
# The scanner runs in its own container rather than from the host: it needs a
# JVM and a Node runtime (for the TypeScript and Vue analysers) and the image
# carries both, so this stays a one-dependency setup.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TOKEN_FILE="$ROOT/.sonar/token"

if [ ! -f "$TOKEN_FILE" ]; then
    echo "No analysis token at .sonar/token. Run: make sonar-up" >&2
    exit 1
fi

if ! docker network inspect unbubble-sonar >/dev/null 2>&1; then
    echo "The SonarQube stack is not running. Run: make sonar-up" >&2
    exit 1
fi

mkdir -p "$ROOT/.sonar/home" "$ROOT/.sonar/work"

# The repo is mounted at its own absolute path, not at the image's /usr/src,
# because coverage.py writes the checkout's absolute path into coverage.xml as
# <source>. Mounted anywhere else that prefix resolves to nothing inside the
# container and every file in the report is silently dropped -- an analysis
# that succeeds and reports 0% coverage, which is the wrong kind of failure.
exec docker run --rm \
    --network unbubble-sonar \
    --user "$(id -u):$(id -g)" \
    -e SONAR_HOST_URL=http://sonarqube:9000 \
    -e SONAR_TOKEN="$(cat "$TOKEN_FILE")" \
    -e SONAR_SCANNER_OPTS="-Xmx2g" \
    `# The image's own ~/.sonar belongs to its uid 1000, which is not ours.` \
    `# Pointing both HOME and the scanner cache into the repo keeps the` \
    `# downloaded analysers between runs, which is what makes the second` \
    `# analysis fast and the first the only one that asks the server for` \
    `# anything but results.` \
    -e HOME="$ROOT/.sonar/home" \
    -e SONAR_USER_HOME="$ROOT/.sonar/home" \
    `# The image's entrypoint injects both of these on the command line, where` \
    `# they beat anything sonar-project.properties says. Its default working` \
    `# directory is a /tmp path pre-created for the image's own uid, which is` \
    `# not the uid we run as, so the analysis dies before it reads a single` \
    `# file. These are the image's own knobs for it; the properties file keeps` \
    `# its equivalent settings for anyone running the scanner without Docker.` \
    -e SONAR_PROJECT_BASE_DIR="$ROOT" \
    -e SCANNER_WORKDIR_PATH="$ROOT/.sonar/work" \
    -v "$ROOT:$ROOT" \
    -w "$ROOT" \
    sonarsource/sonar-scanner-cli:latest "$@"
