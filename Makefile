# unbubble.ch -- common tasks. `make help` lists everything.

SHELL := /bin/bash
COMPOSE := docker compose
SONAR_COMPOSE := docker compose -f deploy/sonarqube/docker-compose.yml
ALEMBIC := cd packages/core && uv run alembic

# Machine-specific settings, untracked, optional. Anything a checkout cannot
# know belongs here rather than in a default below -- one person's server
# address is not a sensible fallback for everybody else's. Recognised keys:
# PROD_HOST, PROD_USER, PROD_DIR, PROD_SSH_KEY.
-include .make.local

PROD_HOST ?=
PROD_USER ?= ubuntu
PROD_DIR ?= /opt/unbubble
PROD_SSH_KEY ?= $(HOME)/.ssh/unbubble-prod
PROD_SSH := ssh -i $(PROD_SSH_KEY) -o BatchMode=yes -o StrictHostKeyChecking=yes $(PROD_USER)@$(PROD_HOST)

# Every prod target goes through a host, and an unset one would otherwise
# expand to `ubuntu@`, whose error names neither the cause nor the fix.
require-prod-host:
	@test -n "$(PROD_HOST)" || { \
		echo "PROD_HOST is not set. Put it in .make.local (untracked) or pass"; \
		echo "it per call: make $(MAKECMDGOALS) PROD_HOST=..."; exit 1; }
.PHONY: require-prod-host

# The local stack, plus a machine-specific override when one exists. Compose
# ignores its own docker-compose.override.yml convention as soon as -f is
# passed, so the file has to be named here.
COMPOSE_LOCAL := -f docker-compose.yml -f docker-compose.local.yml \
	$(if $(wildcard docker-compose.tailnet.yml),-f docker-compose.tailnet.yml)

.DEFAULT_GOAL := help

.PHONY: help
help: ## Show this help
	@grep -hE '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-26s\033[0m %s\n", $$1, $$2}'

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
	$(COMPOSE) --profile local-inference $(COMPOSE_LOCAL) up -d --build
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

# Both backfills exist because `fetch_fulltext` only ever selects articles at
# `fulltext_status == PENDING`: once an article reaches a terminal status it is
# never revisited, so a field added to the fetch path later is filled for new
# articles and stays NULL for every older one. Each fills only NULL and never
# overwrites, so both are safe to re-run and safe to interrupt.
.PHONY: backfill-previews
backfill-previews: ## Fill missing preview images (ARGS="<limit> [--all]", default 200, story members only)
	uv run python -m unbubble_pipeline.backfill_previews $(ARGS)

.PHONY: backfill-public-previews
backfill-public-previews: ## Fill missing article teasers (ARGS="--limit 200 [--story <slug>]")
	uv run python -m unbubble_pipeline.backfill_public_previews $(ARGS)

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

.PHONY: client-generate
client-generate: ## Regenerate the typed frontend client from the committed spec
	pnpm --filter @unbubble/web generate:client

.PHONY: client
client: openapi client-generate ## Regenerate the spec and the typed frontend client

.PHONY: openapi-check
openapi-check: openapi ## Fail if the committed spec no longer matches the API
	@git diff --quiet -- openapi.json || { \
		echo 'openapi.json is stale. Run `make client` and commit the result.' >&2; \
		git --no-pager diff -- openapi.json; exit 1; }

.PHONY: client-check
client-check: client-generate ## Fail if the committed client no longer matches the committed spec
	@git diff --quiet -- apps/web/app/client || { \
		echo 'The generated client is stale. Run `make client` and commit.' >&2; \
		git --no-pager diff --stat -- apps/web/app/client; exit 1; }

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

# Python and frontend stay on separate targets because CI installs one
# toolchain per job: the Python jobs have no pnpm and the web job has no uv.

.PHONY: lint-py
lint-py: ## Lint Python
	uv run ruff format --check .
	uv run ruff check .

.PHONY: lint-web
lint-web: ## Lint the frontend
	pnpm --filter @unbubble/web lint

.PHONY: lint
lint: lint-py lint-web ## Lint everything

.PHONY: types-py
types-py: ## Typecheck Python
	uv run mypy packages/core/src services/api/src services/pipeline/src

.PHONY: types-web
types-web: ## Typecheck the frontend
	pnpm --filter @unbubble/web typecheck

.PHONY: types
types: types-py types-web ## Typecheck everything

.PHONY: test
test: ## Run the Python test suite
	uv run pytest

# Split by toolchain like lint and types are, and for the same reason: the
# Python jobs have no pnpm and the web job has no uv.
.PHONY: test-web
test-web: ## Run the frontend test suite
	pnpm --filter @unbubble/web test

.PHONY: web-build
web-build: ## Production build of the frontend
	pnpm --filter @unbubble/web build

.PHONY: check
check: lint types test test-web migration-check web-build openapi-check client-check ## Everything CI runs

# --- sonarqube (local, offline) ---------------------------------------------

.PHONY: sonar-pull
sonar-pull: ## Fetch the SonarQube images (the only step here that needs a network)
	docker pull sonarqube:community
	docker pull postgres:17-alpine
	docker pull sonarsource/sonar-scanner-cli:latest

.PHONY: sonar-up
sonar-up: ## Start the local SonarQube and mint an analysis token
	@./deploy/sonarqube/preflight.sh
	$(SONAR_COMPOSE) up -d
	@./deploy/sonarqube/bootstrap.sh

.PHONY: sonar-down
sonar-down: ## Stop the local SonarQube, keeping its analysis history
	$(SONAR_COMPOSE) down

.PHONY: sonar-logs
sonar-logs: ## Follow the SonarQube logs
	$(SONAR_COMPOSE) logs -f sonarqube

.PHONY: sonar-reset
sonar-reset: ## Throw the SonarQube instance away, history and credentials included
	$(SONAR_COMPOSE) down -v
	rm -rf .sonar

.PHONY: sonar-coverage
sonar-coverage: ## Run the Python tests and write the coverage report Sonar reads
	@mkdir -p .sonar
	uv run pytest \
		--cov=unbubble_core --cov=unbubble_api --cov=unbubble_pipeline \
		--cov-report=xml:.sonar/coverage.xml

.PHONY: sonar-scan
sonar-scan: ## Analyse the working tree (ARGS="-Dsonar.verbose=true")
	./deploy/sonarqube/scan.sh $(ARGS)

.PHONY: sonar
sonar: sonar-coverage sonar-scan ## Measure coverage, then analyse
	@echo "http://localhost:$${SONAR_PORT:-9001}/dashboard?id=unbubble"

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

# Every script below sources .env itself, so these targets stay one line and
# work the same from a shell, a make target or a bare SSH command.

.PHONY: restore
restore: ## Restore all three databases from a local set: make restore SET=backups/<stamp>
	@test -n "$(SET)" || { echo 'usage: make restore SET=backups/<timestamp>' >&2; exit 1; }
	./deploy/scripts/restore.sh "$(SET)"

.PHONY: prod-restore
prod-restore: require-prod-host ## DANGEROUS: restore production from a set on the VPS: make prod-restore SET=...
	@test -n "$(SET)" || { echo 'usage: make prod-restore SET=backups/<timestamp>' >&2; exit 1; }
	ssh -t -i $(PROD_SSH_KEY) -o StrictHostKeyChecking=yes $(PROD_USER)@$(PROD_HOST) \
		'cd $(PROD_DIR) && ./deploy/scripts/restore.sh "$(SET)"'

.PHONY: restore-drill
restore-drill: ## Phase 6 drill: fetch the newest remote backup set and restore it here, timed
	@set -a; . ./.env; set +a; \
	remote="$${UNBUBBLE_BACKUP_REMOTE:-unbubble-backup-crypt:unbubble-db}"; \
	stamp="$$(rclone lsf --dirs-only "$$remote" | sort | tail -1 | tr -d /)"; \
	test -n "$$stamp" || { echo "no backup sets in $$remote" >&2; exit 1; }; \
	echo "restoring $$stamp from $$remote"; \
	rclone copy "$$remote/$$stamp" "backups/$$stamp"; \
	time ./deploy/scripts/restore.sh "backups/$$stamp"

.PHONY: umami-db
umami-db: ## Create Umami's role and database on the running Postgres (idempotent)
	./deploy/scripts/ensure-umami-db.sh

.PHONY: backup-remote
backup-remote: ## (Re)configure the encrypted rclone backup remote from .env
	./deploy/scripts/configure-backup-remote.sh

.PHONY: backup-cron
backup-cron: ## Install or refresh the nightly backup cron entry for this checkout
	./deploy/scripts/install-backup-cron.sh

.PHONY: vps-cloud-init
vps-cloud-init: ## Print the VPS bootstrap cloud-config to paste into the provider console
	@cat deploy/cloud-init.yaml

.PHONY: prod-status
prod-status: require-prod-host ## Show production services, health, and the deployed image tag
	$(PROD_SSH) 'cd $(PROD_DIR) && grep "^IMAGE_TAG=" .env | tail -1 && docker compose --env-file .env -f docker-compose.yml ps'

.PHONY: prod-logs
prod-logs: require-prod-host ## Follow production logs (SERVICE=api by default)
	$(PROD_SSH) 'cd $(PROD_DIR) && docker compose --env-file .env -f docker-compose.yml logs -f --tail=100 $(or $(SERVICE),api)'

.PHONY: prod-backup
prod-backup: require-prod-host ## Create and verify an immediate encrypted production backup
	$(PROD_SSH) 'cd $(PROD_DIR) && ./deploy/scripts/configure-backup-remote.sh && ./deploy/scripts/backup.sh'

.PHONY: prod-sync-env
prod-sync-env: require-prod-host ## Upload local .env.production to the VPS (does not restart services)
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
	$(COMPOSE) $(COMPOSE_LOCAL) exec -T dagster-webserver uv run --no-sync python -m unbubble_pipeline.ops $(ARGS)
