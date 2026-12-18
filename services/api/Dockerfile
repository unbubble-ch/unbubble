# syntax=docker/dockerfile:1
# Build context is the repo root: the API depends on the workspace package
# `packages/core`, so both must be present.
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

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Stamped by `make deploy` so a running container can say which commit it is.
# `make health` compares it against HEAD; a mismatch means someone ran
# `up -d` without a build, which is how three containers ran two-day-old code
# on 2026-08-27.
ARG GIT_SHA=unknown
ENV UNBUBBLE_GIT_SHA=$GIT_SHA

# Dependency layer: unchanged application code must not invalidate this.
COPY pyproject.toml uv.lock ./
COPY packages/core/pyproject.toml packages/core/
COPY services/api/pyproject.toml services/api/
COPY services/pipeline/pyproject.toml services/pipeline/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-workspace --no-dev --package unbubble-api

COPY packages/core packages/core
COPY services/api services/api
COPY prompts prompts
COPY seeds seeds
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package unbubble-api

RUN useradd --create-home --uid 10001 unbubble && chown -R unbubble:unbubble /app
USER unbubble

EXPOSE 8000
CMD ["uv", "run", "--no-sync", "uvicorn", "unbubble_api.main:app", \
     "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
