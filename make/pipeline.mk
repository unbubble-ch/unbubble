# Operating the pipeline: inspecting what it ingested, re-running parts of it,
# and the review loop. Split out of the main Makefile because `make help` is the
# first thing a contributor runs, and a list of seventy targets answers the
# question "what can I do here" with "too much".
#
# Everything here talks to a database and most of it costs model calls.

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

.PHONY: umami-check
umami-check: ## Before an Umami bump: do the statistics still read right? (TO=<version>, Docker only)
	@test -n "$(TO)" || { echo "usage: make umami-check TO=<version> [FROM=<version>]" >&2; exit 2; }
	uv run python -m unbubble_pipeline.umami_check --to $(TO) $(if $(FROM),--from $(FROM))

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

.PHONY: alert
alert: ## Run the health check and notify Telegram if it fails (what ops-monitor runs every 15 min)
	uv run python -m unbubble_pipeline.alert

.PHONY: ops
ops: ## Run queue tools inside the stack: make ops ARGS="queue|cancel-in-flight|fail-zombies"
	$(COMPOSE) $(COMPOSE_LOCAL) exec -T dagster-webserver uv run --no-sync python -m unbubble_pipeline.ops $(ARGS)
