# unbubble.ch -- common tasks. `make help` lists everything.

SHELL := /bin/bash
COMPOSE := docker compose
ALEMBIC := cd packages/core && uv run alembic
PROD_HOST ?= 203.0.113.10
PROD_USER ?= ubuntu
PROD_DIR ?= /opt/unbubble
PROD_SSH_KEY ?= $(HOME)/.ssh/unbubble-prod
PROD_SSH := ssh -i $(PROD_SSH_KEY) -o BatchMode=yes -o StrictHostKeyChecking=yes $(PROD_USER)@$(PROD_HOST)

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

.PHONY: register-diff
register-diff: ## Where the commercial register disagrees with our seeded legal_form (needs ZEFIX_API_USER/PASSWORD)
	uv run python -m unbubble_pipeline.zefix_diff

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

.PHONY: prod-status
prod-status: ## Show production services, health, and the deployed image tag
	$(PROD_SSH) 'cd $(PROD_DIR) && grep "^IMAGE_TAG=" .env | tail -1 && docker compose --env-file .env -f docker-compose.yml ps'

.PHONY: prod-logs
prod-logs: ## Follow production logs (SERVICE=api by default)
	$(PROD_SSH) 'cd $(PROD_DIR) && docker compose --env-file .env -f docker-compose.yml logs -f --tail=100 $(or $(SERVICE),api)'

.PHONY: prod-backup
prod-backup: ## Create and verify an immediate encrypted production backup
	$(PROD_SSH) 'cd $(PROD_DIR) && ./deploy/scripts/configure-backup-remote.sh && ./deploy/scripts/backup.sh'

.PHONY: prod-sync-env
prod-sync-env: ## Upload local .env.production to the VPS (does not restart services)
	@test -f .env.production || { echo '.env.production is missing' >&2; exit 1; }
	@test "$$(stat -c %a .env.production)" = 600 || { echo '.env.production must have mode 600' >&2; exit 1; }
	scp -i $(PROD_SSH_KEY) -o BatchMode=yes -o StrictHostKeyChecking=yes .env.production $(PROD_USER)@$(PROD_HOST):$(PROD_DIR)/.env.production.upload
	$(PROD_SSH) 'cd $(PROD_DIR) && tag=$$(sed -n "s/^IMAGE_TAG=//p" .env | tail -1) && install -m 600 .env.production.upload .env && sed -i "s/^UNBUBBLE_ENVIRONMENT=.*/UNBUBBLE_ENVIRONMENT=production/" .env && if [ -n "$$tag" ]; then printf "\\nIMAGE_TAG=%s\\n" "$$tag" >> .env; fi && rm -f .env.production.upload && echo "production env updated; run make prod-deploy if a restart is needed"'

.PHONY: prod-deploy
prod-deploy: ## Manually dispatch the GitHub Actions production release workflow
	@command -v gh >/dev/null || { echo 'gh CLI is required and must be authenticated' >&2; exit 1; }
	gh workflow run release.yml --ref main
	@echo 'release dispatched; monitor with: gh run list --workflow release.yml'

.PHONY: alert
alert: ## Run the health check and notify Telegram if it fails (what ops-monitor runs every 15 min)
	uv run python -m unbubble_pipeline.alert

.PHONY: ops
ops: ## Run queue tools inside the stack: make ops ARGS="queue|cancel-in-flight|fail-zombies"
	$(COMPOSE) -f docker-compose.yml -f docker-compose.local.yml exec -T dagster-webserver uv run --no-sync python -m unbubble_pipeline.ops $(ARGS)
