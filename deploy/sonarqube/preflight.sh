#!/usr/bin/env bash
# The two things that make `make sonar-up` fail in a way the logs do not
# explain: a kernel limit Elasticsearch refuses to start under, and an image
# that is not on this machine yet.
set -euo pipefail

fail=0

# --- vm.max_map_count -------------------------------------------------------
# SonarQube's embedded Elasticsearch treats this as a bootstrap check and exits
# rather than degrading, so the symptom is a container that restarts forever
# with the reason buried in es.log. It is a host setting: the kernel does not
# namespace it, which is why compose cannot set it for us.
# 524288 is SonarQube's documented figure; the bundled Elasticsearch's own
# check is the lower 262144. Requiring the higher one costs nothing and keeps
# this guard correct if a future image raises the bar.
NEEDED=524288
current="$(cat /proc/sys/vm/max_map_count)"
if [ "$current" -lt "$NEEDED" ]; then
    cat >&2 <<MSG
vm.max_map_count is $current; SonarQube requires $NEEDED.

  now:        sudo sysctl -w vm.max_map_count=$NEEDED
  and across reboots:
              echo 'vm.max_map_count=$NEEDED' | sudo tee /etc/sysctl.d/99-sonarqube.conf

MSG
    fail=1
fi

# --- images -----------------------------------------------------------------
# Checked here because pulling is the one step in this whole setup that needs a
# network, and the point of the setup is that nothing else does.
for image in sonarqube:community postgres:17-alpine sonarsource/sonar-scanner-cli:latest; do
    if ! docker image inspect "$image" >/dev/null 2>&1; then
        echo "missing image: $image  ->  make sonar-pull (needs a network, once)" >&2
        fail=1
    fi
done

exit $fail
