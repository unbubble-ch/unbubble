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

# The local stack, plus a machine-specific override when one exists. Compose
# ignores its own docker-compose.override.yml convention as soon as -f is
# passed, so the file has to be named here.
COMPOSE_LOCAL := -f docker-compose.yml -f docker-compose.local.yml \
	$(if $(wildcard docker-compose.tailnet.yml),-f docker-compose.tailnet.yml)

# The rest of the targets, by what they are for. Split because `make help` is
# the first thing a contributor runs, and answering "what can I do here" with
# seventy targets is the same as not answering.
include make/pipeline.mk
include make/prod.mk
include make/sonar.mk

.DEFAULT_GOAL := help

.PHONY: help
help: ## Show the targets a contributor needs
	@grep -hE '^[a-zA-Z_-]+:.*?## ' Makefile \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-26s\033[0m %s\n", $$1, $$2}'
	@echo ""
	@echo "  Also: make help-pipeline, help-prod, help-sonar"

.PHONY: help-pipeline help-prod help-sonar
help-pipeline: ## Operating the pipeline: ingest, review, backfills
	@grep -hE '^[a-zA-Z_-]+:.*?## ' make/pipeline.mk \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-26s\033[0m %s\n", $$1, $$2}'
help-prod: ## Releases, backups, anything over SSH
	@grep -hE '^[a-zA-Z_-]+:.*?## ' make/prod.mk \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-26s\033[0m %s\n", $$1, $$2}'
help-sonar: ## The local, offline SonarQube
	@grep -hE '^[a-zA-Z_-]+:.*?## ' make/sonar.mk \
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
# A prompt change shows up in review as the diff of what a model reads. Run
# after a deliberate change to a prompt file or to the code that fills one,
# and read the diff before committing it.
.PHONY: golden-prompts
golden-prompts: ## Rewrite the committed prompt renders after a deliberate change
	UNBUBBLE_UPDATE_GOLDEN=1 uv run pytest -q services/pipeline/tests/test_prompt_renders.py

.PHONY: test-web
test-web: ## Run the frontend test suite
	pnpm --filter @unbubble/web test

.PHONY: web-build
web-build: ## Production build of the frontend
	pnpm --filter @unbubble/web build

# Against the build, not `nuxt dev`: the two resolve the page head on different
# schedules, and only the build is what a crawler reads. A stub API inside the
# test stands in for FastAPI, so no database is needed.
.PHONY: web-smoke
web-smoke: web-build ## Titles, canonicals and redirects of the production build
	pnpm --filter @unbubble/web test:smoke

.PHONY: test-cov
test-cov: ## Python tests with a coverage report (what CI publishes)
	uv run pytest --cov=unbubble_core --cov=unbubble_api --cov=unbubble_pipeline \
		--cov-report=term-missing --cov-report=xml:coverage.xml

# Built, never pushed. A Dockerfile only breaks at build time, so until this ran
# on pull requests the first sign of a broken one was a failed release.
.PHONY: images
images: ## Build every container image without pushing
	docker build -f services/api/Dockerfile -t unbubble-api:ci .
	docker build -f services/pipeline/Dockerfile -t unbubble-pipeline:ci .
	docker build -f apps/web/Dockerfile -t unbubble-web:ci .
	docker build -f deploy/caddy/Dockerfile -t unbubble-caddy:ci deploy/caddy

# A digest pin keeps the scan from becoming the supply-chain hole it looks
# for: in March 2026 Trivy's Docker Hub images and its GitHub Action tags were
# republished with credential-stealing code (GHSA-69fq-xp46-6x23).
TRIVY_IMAGE := aquasec/trivy:0.77.0@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36
TRIVY := docker run --rm -e TRIVY_USERNAME -e TRIVY_PASSWORD \
	-v unbubble-trivy-cache:/root/.cache $(TRIVY_IMAGE) image --quiet --scanners vuln \
	--severity HIGH,CRITICAL --ignore-unfixed
# Every image the production Compose file runs, as `config` resolves it:
# GHCR_OWNER and IMAGE_TAG pick the release images, profiles are left out.
COMPOSE_IMAGES = $(shell $(COMPOSE) -f docker-compose.yml config --images 2>/dev/null | sort -u)

# Only findings with a published fix, because only those are actionable.
# Our own images fail the target: their fix is a rebuild, which a release does
# (SECURITY_REFRESH). Third-party findings are reported but do not fail it:
# their fix is an upstream release, which Dependabot proposes as a PR. A scan
# that cannot run at all, such as a failed pull, fails either way.
.PHONY: scan-images
scan-images: ## Scan the production images for fixable HIGH/CRITICAL CVEs
	@status=0; \
	for image in $(COMPOSE_IMAGES); do \
		case "$$image" in \
			*/unbubble-*) echo "== $$image"; $(TRIVY) --exit-code 1 "$$image" || status=1 ;; \
			*) echo "== $$image (third party, reported only)"; $(TRIVY) "$$image" || status=1 ;; \
		esac; \
	done; \
	exit $$status

.PHONY: check
check: lint types test test-web migration-check web-build web-smoke openapi-check client-check ## Everything CI runs

# --- sonarqube (local, offline) ---------------------------------------------

# --- ops --------------------------------------------------------------------

# Every script below sources .env itself, so these targets stay one line and
# work the same from a shell, a make target or a bare SSH command.
