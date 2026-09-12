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

# Measures, changes nothing. Whether a preview image can be shown at all turns
# on whether its photographer can be named, and no two publishers state that
# the same way -- so the mechanisms are counted before anything is built to
# depend on one.
.PHONY: survey-image-credits
survey-image-credits: ## Measure which outlets state a readable photo credit (ARGS="<per-outlet> [--out=PATH]")
	uv run python -m unbubble_pipeline.survey_image_credits $(ARGS)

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
