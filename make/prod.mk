# Production: releases, backups and anything that opens an SSH connection.
# Every target here needs PROD_HOST, which lives in the untracked .make.local
# (see the main Makefile), so a checkout without one refuses rather than
# failing in ssh's words instead of ours.

# Every prod target goes through a host, and an unset one would otherwise
# expand to `ubuntu@`, whose error names neither the cause nor the fix.
require-prod-host:
	@test -n "$(PROD_HOST)" || { \
		echo "PROD_HOST is not set. Put it in .make.local (untracked) or pass"; \
		echo "it per call: make $(MAKECMDGOALS) PROD_HOST=..."; exit 1; }
.PHONY: require-prod-host

.PHONY: backup
backup: ## Take a local pg_dump into backups/
	./deploy/scripts/backup.sh

.PHONY: build
build: ## Build all container images
	$(COMPOSE) build

.PHONY: deploy
deploy: ## Build (SHA-tagged), cancel in-flight runs, recreate, verify the running SHA
	./deploy/scripts/deploy.sh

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

.PHONY: sync-prod-db
sync-prod-db: require-prod-host ## Copy production's application DB into the local stack and migrate it (ARGS="--with-vectors" for Qdrant too)
	PROD_HOST=$(PROD_HOST) PROD_USER=$(PROD_USER) PROD_DIR=$(PROD_DIR) PROD_SSH_KEY=$(PROD_SSH_KEY) \
		./deploy/scripts/sync-prod-db.sh $(ARGS)
	$(MAKE) migrate

.PHONY: prod-deploy
prod-deploy: ## Manually dispatch the GitHub Actions production release workflow
	@command -v gh >/dev/null || { echo 'gh CLI is required and must be authenticated' >&2; exit 1; }
	gh workflow run release.yml --ref main
	@echo 'release dispatched; monitor with: gh run list --workflow release.yml'
