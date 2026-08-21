# perspekt.ch -- common tasks. `make help` lists everything.

SHELL := /bin/bash
COMPOSE := docker compose
ALEMBIC := cd packages/core && uv run alembic

.DEFAULT_GOAL := help

.PHONY: help
help: ## Show this help
	@grep -hE '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

# --- setup -----------------------------------------------------------------

.PHONY: install
install: ## Install Python and Node dependencies
	uv sync
	pnpm install

.PHONY: up
up: ## Start local infrastructure (Postgres + Qdrant only)
	$(COMPOSE) -f docker-compose.yml -f docker-compose.dev.yml up -d postgres qdrant

.PHONY: down
down: ## Stop everything
	$(COMPOSE) down

.PHONY: stack
stack: ## Run the whole production stack locally (no TLS, ports published)
	$(COMPOSE) -f docker-compose.yml -f docker-compose.local.yml up -d --build
	@echo "api      http://localhost:8000/docs"
	@echo "web      http://localhost:3000/de"
	@echo "dagster  http://localhost:3001"

.PHONY: stack-logs
stack-logs: ## Follow the pipeline logs of the local stack
	$(COMPOSE) logs -f dagster-daemon dagster-code

.PHONY: ingest-status
ingest-status: ## Feed health and article counts
	uv run python -m perspekt_pipeline.status

.PHONY: benchmark-pool
benchmark-pool: ## Regenerate the embedding benchmark's retrieval corpus
	uv run python -m perspekt_pipeline.export_pool

.PHONY: review
review: ## Approve syntheses for publication (ARGS="approve <slug>")
	uv run python -m perspekt_pipeline.review $(ARGS)

.PHONY: stories
stories: ## Eyeball the clustered stories (--cross, --rejected)
	uv run python -m perspekt_pipeline.stories $(ARGS)

.PHONY: bootstrap
bootstrap: up migrate seed ## Fresh local environment, ready to run

# --- database ---------------------------------------------------------------

.PHONY: migrate
migrate: ## Apply all migrations
	$(ALEMBIC) upgrade head

.PHONY: migration
migration: ## Autogenerate a migration: make migration m="add vote entity"
	$(ALEMBIC) revision --autogenerate -m "$(m)"

.PHONY: migration-check
migration-check: ## Fail if models and migrations have drifted apart
	$(ALEMBIC) check

.PHONY: seed
seed: ## Load owners, newsrooms, outlets, feeds and ratings from seeds/
	uv run perspekt-seed

# --- run --------------------------------------------------------------------

.PHONY: api
api: ## Run the API with reload
	uv run uvicorn perspekt_api.main:app --reload --port 8000

.PHONY: web
web: ## Run the Nuxt dev server
	pnpm --filter @perspekt/web dev

.PHONY: dagster
dagster: ## Run the Dagster UI locally
	DAGSTER_HOME=$(PWD)/.dagster_home uv run dagster dev \
		-m perspekt_pipeline.definitions

# --- contract ---------------------------------------------------------------

.PHONY: openapi
openapi: ## Regenerate the committed OpenAPI spec
	uv run perspekt-export-openapi openapi.json

.PHONY: client
client: openapi ## Regenerate the typed frontend client from the spec
	pnpm --filter @perspekt/web generate:client

# --- quality ----------------------------------------------------------------

.PHONY: fmt
fmt: ## Format Python and fix lint
	uv run ruff format .
	uv run ruff check --fix .
	pnpm --filter @perspekt/web exec eslint . --fix

.PHONY: lint
lint: ## Lint everything
	uv run ruff format --check .
	uv run ruff check .
	pnpm --filter @perspekt/web lint

.PHONY: types
types: ## Typecheck everything
	uv run mypy packages/core/src services/api/src services/pipeline/src
	pnpm --filter @perspekt/web typecheck

.PHONY: test
test: ## Run the Python test suite
	uv run pytest

.PHONY: check
check: lint types test migration-check ## Everything CI runs

# --- ops --------------------------------------------------------------------

.PHONY: backup
backup: ## Take a local pg_dump into backups/
	./deploy/scripts/backup.sh

.PHONY: build
build: ## Build all container images
	$(COMPOSE) build
