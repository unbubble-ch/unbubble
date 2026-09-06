# unbubble.ch -- common tasks. `make help` lists everything.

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
	$(COMPOSE) --profile local-inference -f docker-compose.yml -f docker-compose.local.yml up -d --build
	@echo "api      http://localhost:8000/docs"
	@echo "web      http://localhost:3000/de"
	@echo "dagster  http://localhost:3001"

.PHONY: stack-logs
stack-logs: ## Follow the pipeline logs of the local stack
	$(COMPOSE) logs -f dagster-daemon dagster-code

.PHONY: ingest-status
ingest-status: ## Feed health and article counts
	uv run python -m unbubble_pipeline.status

.PHONY: people
people: ## Refresh Wikidata facts and Commons portraits for seeded QIDs
	uv run python -m unbubble_pipeline.wikidata

.PHONY: people-diff
people-diff: ## Where Wikidata disagrees with our seeded facts
	uv run python -m unbubble_pipeline.wikidata_diff

.PHONY: prune
prune: ## Drop story members the clustering disagrees with (ARGS="<slug> --apply")
	uv run python -m unbubble_pipeline.prune $(ARGS)

.PHONY: quality
quality: ## Weekly quality report (ARGS="--days 30")
	uv run python -m unbubble_pipeline.quality $(ARGS)

.PHONY: bot
bot: ## Run the Telegram review bot (approve stories from a phone)
	uv run python -m unbubble_pipeline.telegram_bot

.PHONY: frontpage
frontpage: ## Can the front page fill its sections? (published vs all candidates)
	uv run python -m unbubble_api.capacity

.PHONY: health
health: ## Is inference healthy? Model call success, spend, backlog, feeds
	uv run python -m unbubble_pipeline.health

.PHONY: benchmark-pool
benchmark-pool: ## Regenerate the embedding benchmark's retrieval corpus
	uv run python -m unbubble_pipeline.export_pool

.PHONY: review
review: ## Approve syntheses for publication (ARGS="approve <slug>")
	uv run python -m unbubble_pipeline.review $(ARGS)

.PHONY: stories
stories: ## Eyeball the clustered stories (--cross, --rejected)
	uv run python -m unbubble_pipeline.stories $(ARGS)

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
	uv run unbubble-seed

# --- run --------------------------------------------------------------------

.PHONY: api
api: ## Run the API with reload
	uv run uvicorn unbubble_api.main:app --reload --port 8000

.PHONY: web
web: ## Run the Nuxt dev server
	pnpm --filter @unbubble/web dev

.PHONY: dagster
dagster: ## Run the Dagster UI locally
	DAGSTER_HOME=$(PWD)/.dagster_home uv run dagster dev \
		-m unbubble_pipeline.definitions

# --- contract ---------------------------------------------------------------

.PHONY: openapi
openapi: ## Regenerate the committed OpenAPI spec
	uv run unbubble-export-openapi openapi.json

.PHONY: client
client: openapi ## Regenerate the typed frontend client from the spec
	pnpm --filter @unbubble/web generate:client

.PHONY: map
map: ## Rebuild the language-region map asset from its base map
	# shapely is ephemeral on purpose: nothing at runtime needs it, and what
	# ships is the generated JSON. See docs/decisions/0008.
	uv run --with shapely python tools/geo/build_language_regions.py

# --- quality ----------------------------------------------------------------

.PHONY: fmt
fmt: ## Format Python and fix lint
	uv run ruff format .
	uv run ruff check --fix .
	pnpm --filter @unbubble/web exec eslint . --fix

.PHONY: lint
lint: ## Lint everything
	uv run ruff format --check .
	uv run ruff check .
	pnpm --filter @unbubble/web lint

.PHONY: types
types: ## Typecheck everything
	uv run mypy packages/core/src services/api/src services/pipeline/src
	pnpm --filter @unbubble/web typecheck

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

.PHONY: deploy
deploy: ## Build (SHA-tagged), cancel in-flight runs, recreate, verify the running SHA
	./deploy/scripts/deploy.sh

.PHONY: alert
alert: ## Run the health check and notify Telegram if it fails (what ops-monitor runs every 15 min)
	uv run python -m unbubble_pipeline.alert

.PHONY: ops
ops: ## Run queue tools inside the stack: make ops ARGS="queue|cancel-in-flight|fail-zombies"
	$(COMPOSE) -f docker-compose.yml -f docker-compose.local.yml exec -T dagster-webserver uv run --no-sync python -m unbubble_pipeline.ops $(ARGS)
