# syntax=docker/dockerfile:1
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim@sha256:e5b65587bce7de595f299855d7385fe7fca39b8a74baa261ba1b7147afa78e58

# The uv image is rebuilt on uv releases, not on Debian security releases, so
# even its newest digest can carry OpenSSL, GnuTLS and glibc fixes that Debian
# shipped weeks earlier. Upgrading here makes every release pick them up.
# Changes once a week in release builds, so the cached layer below is rebuilt
# and picks up new Debian fixes instead of replaying the first upgrade forever.
ARG SECURITY_REFRESH=""
RUN apt-get update \
 && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/*

# The venv on PATH, because the DockerRunLauncher starts run containers with
# `dagster api execute_run ...` directly -- not through `uv run`. Without this
# every launched run died at container init with `exec: "dagster": executable
# file not found in $PATH` (2026-08-27, the first runs after switching launchers).
ENV PATH="/app/.venv/bin:$PATH"
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PYTHONUNBUFFERED=1 \
    DAGSTER_HOME=/opt/dagster/home

WORKDIR /app

# Stamped by `make deploy` so a running container can say which commit it is.
# `make health` compares it against HEAD; a mismatch means someone ran
# `up -d` without a build, which is how three containers ran two-day-old code
# on 2026-08-27.
ARG GIT_SHA=unknown
ENV UNBUBBLE_GIT_SHA=$GIT_SHA

COPY pyproject.toml uv.lock ./
COPY packages/core/pyproject.toml packages/core/
COPY services/api/pyproject.toml services/api/
COPY services/pipeline/pyproject.toml services/pipeline/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-workspace --package unbubble-pipeline

COPY packages/core packages/core
COPY services/pipeline services/pipeline
COPY prompts prompts
COPY seeds seeds
COPY deploy/dagster/dagster.yaml /opt/dagster/home/dagster.yaml
COPY deploy/dagster/workspace.yaml /opt/dagster/workspace.yaml
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --package unbubble-pipeline

# /opt/dagster/home/storage must exist in the image, and be owned by the
# runtime user, before the named volume is mounted over it. Docker initialises
# an empty named volume from the image content -- but only if the path exists;
# otherwise it creates it root-owned and the container, which runs as uid
# 10001, cannot write there. That failure only appears under Compose, never in
# a manual run with a host-side DAGSTER_HOME, which is precisely why the
# unattended acceptance run exists.
RUN useradd --create-home --uid 10001 unbubble && \
    mkdir -p /opt/dagster/home/storage /opt/dagster/home/compute_logs && \
    chown -R unbubble:unbubble /app /opt/dagster
USER unbubble

EXPOSE 4000
CMD ["uv", "run", "--no-sync", "dagster", "api", "grpc", \
     "-h", "0.0.0.0", "-p", "4000", "-m", "unbubble_pipeline.definitions"]
