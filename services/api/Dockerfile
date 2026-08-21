# syntax=docker/dockerfile:1
# Build context is the repo root: the API depends on the workspace package
# `packages/core`, so both must be present.
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PYTHONUNBUFFERED=1

WORKDIR /app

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
