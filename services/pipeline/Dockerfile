# syntax=docker/dockerfile:1
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PYTHONUNBUFFERED=1 \
    DAGSTER_HOME=/opt/dagster/home

WORKDIR /app

COPY pyproject.toml uv.lock ./
COPY packages/core/pyproject.toml packages/core/
COPY services/api/pyproject.toml services/api/
COPY services/pipeline/pyproject.toml services/pipeline/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-workspace --package perspekt-pipeline

COPY packages/core packages/core
COPY services/pipeline services/pipeline
COPY prompts prompts
COPY seeds seeds
COPY deploy/dagster/dagster.yaml /opt/dagster/home/dagster.yaml
COPY deploy/dagster/workspace.yaml /opt/dagster/workspace.yaml
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --package perspekt-pipeline

# spaCy news models for DE/FR/IT. Named entities -- people, places, dates --
# transfer well across languages and give the lexical boost that stops
# cross-language clustering from resting on embeddings alone (CLAUDE.md 4.4).
RUN --mount=type=cache,target=/root/.cache/uv \
    uv run --no-sync python -m spacy download de_core_news_sm && \
    uv run --no-sync python -m spacy download fr_core_news_sm && \
    uv run --no-sync python -m spacy download it_core_news_sm

RUN useradd --create-home --uid 10001 perspekt && \
    mkdir -p /opt/dagster/home && \
    chown -R perspekt:perspekt /app /opt/dagster
USER perspekt

EXPOSE 4000
CMD ["uv", "run", "--no-sync", "dagster", "api", "grpc", \
     "-h", "0.0.0.0", "-p", "4000", "-m", "perspekt_pipeline.definitions"]
