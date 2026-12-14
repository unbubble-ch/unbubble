# Runbook

How to operate the live pipeline, indexed by the task you actually have. Every
entry here was needed at least once in production; the dates are kept inline as
provenance, because a lesson is easier to trust when you can see what it cost
and when. The reasoning behind the design is in
[`ARCHITECTURE.md`](ARCHITECTURE.md) section 5; the production layout, release
path and secrets are in [`deployment.md`](deployment.md).

## The one rule

**Never run `dagster asset materialize` on the host against the production
database.** It bypasses the run queue, so it neither respects the concurrency
limits nor shows in the run history — and it keeps every freshness metric green
while the schedule is dead. Use `make ops ARGS="backfill ..."` or
`dagster job launch`, which go through the queue.

## Find your task

| If you… | Go to |
| --- | --- |
| want to know whether it is working | [Is it healthy?](#is-it-healthy) |
| are shipping a change | [Deploy](#deploy) |
| see runs queued and nothing running | [The queue is stuck](#the-queue-is-stuck) |
| see one lane failing every tick | [A lane fails on every tick](#a-lane-fails-on-every-tick) |
| see no new stories, or a story stuck unpublished | [Nothing is publishing](#nothing-is-publishing) |
| changed a prompt or a model | [Re-synthesise in bulk](#re-synthesise-in-bulk) |
| lost the database | [Restore from backup](#restore-from-backup) |
| have to stop reading an outlet | [Drop a source](#drop-a-source) |
| see one outlet's article listed twice on a story page | [One article stored twice](#one-article-stored-twice) |
| want older stories to name the story they follow | [Link follow-up stories](#link-follow-up-stories) |
| have to get a file out of git history | [Purge a file from history](#purge-a-file-from-history) |
| are rotating a key or adding an environment variable | [Keys and environment](#keys-and-environment) |
| are worried about the disk | [Disk and growth](#disk-and-growth) |
| want to prove the failure paths still work | [Failure drills](#failure-drills) |
| want a whole topic out of the corpus | [Filter a topic out](#filter-a-topic-out) |
| see the front page with no pictures | [Preview images have no credits](#preview-images-have-no-credits) |
| get asked to approve a story while in private alpha | [Telegram asks for approval it should not need](#telegram-asks-for-approval-it-should-not-need) |

---

## Is it healthy?

Two endpoints on the API: `/health` is liveness (process up, DB answers) and
`/ready` is readiness — 503 with the reason unless the database answers, the
migration head matches the code, published stories exist and reference data is
seeded. The compose healthcheck and any uptime monitor use `/ready`. The API
also refuses to *start* on the same conditions, so a bad deploy fails at
`make deploy`'s verify step rather than serving 500s.


```
make health
```

Sections, top to bottom:

- **scheduler** — Dagster's own run table. `queued`, `started`, the image SHA
  the containers run, and the last success per lane (`ingest` must succeed
  every 90 min, `synthesise` every 3 h). Any of these red means the schedule is
  not doing its job, whatever the rest of the page says.
- **last activity** — newest article, model call and synthesis. Three hours of
  silence is a stopped pipeline, not a quiet news day.
- **model calls / spend today** — per purpose over 24 h, and today's CHF against
  the daily cap (`llm_daily_spend_cap_usd`, default 25). At the cap the LLM
  assets skip their batch and say so here.
- **backlog / feeds** — unextracted story members, stories without a synthesis,
  feeds with consecutive failures.

`ops-monitor` runs this every 15 minutes (and exits loudly if it has no Telegram token or allow-list to alert with) and sends the problem list to the
review bot's Telegram chat when it changes (`unbubble_pipeline.alert`).

### The two lanes

| job | schedule (Europe/Zurich) | what | lane tag |
|---|---|---|---|
| `ingest` | `:07` and `:37` | feeds → full text → embed → cluster → gate → commentary | `unbubble/queue=ingest` |
| `synthesise` | hourly, in the gap after an ingest run (ticks every 5 min, `jobs.synthesis_due`) | Stage 1 extraction, headline gaps, Stage 2 synthesis | `unbubble/queue=hourly` |
| `synthesis_backfill` | manual | the synthesis lane with a story limit and a franc ceiling | `unbubble/queue=hourly` |
| `hourly_pipeline` | manual | everything in one run | both |
| `retention` | `03:30` | purge full text past 30 days | — |
| `methodology_report_refresh` | `:50` | count the corpus, guardrail, triage and cost figures `/v1/methodology` serves | — |

`/v1/methodology` answers **503** until `methodology_report_refresh` has stored
a first set (a fresh database, or the first deploy that carries the table). The
next `:50` tick fixes it; to fix it at once, launch the job from the Dagster UI.
The page prints when the counts were taken, so a set an hour old says so.

Each lane tag is limited to one run at a time (`dagster.yaml`,
`tag_concurrency_limits`), and each schedule skips its tick while a run on its
lane is in flight (`jobs.skip_while_running`). So a slow run delays the next
tick; it never stacks runs.

The synthesis tick also waits for the ingest lane. It starts at most once in
55 minutes, never while an ingest run is in flight, and only within 12
minutes after one finished, so it has the gap before the next ingest tick to
itself; after two hours without a run it starts regardless. Overlapping, the
ingest run attaches articles while drafts are being written and reviewed,
the review refuses drafts for an older source set, and a story that grows in
every ingest run never gets its first release
([evaluation](evaluations/2026-10-02-story-fragmentation.md)). The tick
history shows the reason for every skip.

---

## Deploy

The complete architecture, CI/CD flow, secret locations, backup design, and
production helper commands are in [`docs/deployment.md`](deployment.md).
Use the Makefile rather than memorising SSH or Compose commands.

```
make prod-deploy       # manually dispatch CI; normal path is push to main
make prod-status
```

The GitHub release workflow builds `api`, `web`, and the pipeline image tagged
with the immutable git SHA, creates a verified backup, runs provider contract
checks, cancels in-flight runs, migrates, recreates the stack, and verifies
readiness. Plain `docker compose up -d` does not rebuild and must not be used
for code changes.

Its last step waits for Dagster to start a run created since activation
([deployment.md](deployment.md#normal-release-path), step 6). When it fails
with "Dagster starts no run", the site is serving but the pipeline is not
running. The step's output already lists the recent runs, the daemon
heartbeats with their errors, and the daemon's error lines. To look again:

```
make prod-logs SERVICE=dagster-daemon
# on the VPS, the same check without submitting another run:
docker compose exec -T dagster-webserver uv run --no-sync python -m unbubble_pipeline.ops \
    await-launch --since <activation time, ISO 8601 UTC> --timeout 60
```

Roll back: `IMAGE_TAG=<previous sha> docker compose up -d`.

---

## The queue is stuck

Queued runs with nothing running, or a run that has been `STARTED` for hours,
is the failure this project has actually had: four zombies held the pipeline for
four days while every container reported healthy.

### What to run

```
make ops ARGS="queue"                 # what is queued or running
make ops ARGS="fail-zombies"          # STARTED runs with no event for 30 min
make ops ARGS="cancel-in-flight"      # before recreating dagster-code by hand
```

A **zombie** is a run whose worker died — usually because `dagster-code` was
restarted — and which stays `STARTED` forever, holding a concurrency slot.
Dagster's `DefaultRunLauncher` cannot detect this; `make health` does (a
STARTED run idle for 30 min), and `fail-zombies` clears it. Four of them held
the pipeline for four days once.

### Cancelling a run must stop its container (learned 2026-08-28)

`report_run_canceled` writes a status; it stops nothing. Under the
`DockerRunLauncher` that left two run containers alive for an hour after their
runs read CANCELED -- still calling the model, still holding database
transactions. `ops cancel-in-flight` now terminates through the launcher (which
stops the container) and only *marks* runs that never had a worker. Run
containers carry the label `unbubble.run=1`, and `make deploy` stops anything
still carrying it before migrating. To look for stragglers by hand:

    docker ps -f label=unbubble.run

A container here whose run is terminal in Dagster is a leak: `docker stop` it.

---

## A lane fails on every tick

Containers healthy, the other lane green, and one job that has failed on every
schedule tick since a particular minute. `make health` says only `last ingest
success: Nh ago`, which is the symptom; the reason is in the run's event log,
not in any container's stdout.

### Read the failure

```
ssh <prod> 'cd /opt/unbubble && docker compose exec -T postgres \
  psql -U unbubble -d unbubble_dagster -t -A -c "
    SELECT run_id, pipeline_name, status, create_timestamp
    FROM runs ORDER BY create_timestamp DESC LIMIT 20;"'
```

The first failure's timestamp is the question worth asking first: if it is not
a deploy, nothing about the code changed and the trigger arrived in the data.
Then, for the failing `run_id`:

```
… -c "SELECT step_key, event FROM event_logs
      WHERE run_id='<id>' AND dagster_event_type='STEP_FAILURE';"
```

`event` is JSON; the exception is at `dagster_event.event_specific_data.error`,
with the original under `cause`.

### One bad row used to stop the lane (2026-09-19)

Corriere del Ticino reported on the **Swiss {ai} Weeks**. That is the event's
real name, braces included. `render()` filled the prompt and then scanned the
*result* for `{placeholder}` pairs, so the publisher's own words read as a
placeholder nobody had filled. It raised before the model call -- which is
ahead of the per-article error handling -- so the article was never labelled,
never dead-lettered, and came back in the next batch thirty minutes later.
Eighteen hours of no ingestion, no new stories, and a front page whose newest
story was 21 h old, out of one article.

Two things were wrong and both are fixed. `render()` now validates the
template and never re-reads what it substituted, because a prompt is ours and a
headline is not. And every batch asset runs its items through
`assets._common.per_item`, so an item that raises is that item's dead letter
and not the run's failure -- `fail_if_nothing_worked` still turns a batch that
achieved nothing red, which is what a real outage looks like.

If a lane ever fails this way again, the article is findable directly:

```
… -d unbubble -c "SELECT id, title FROM article
    WHERE is_opinion IS NULL AND published_at > now() - interval '14 days';"
```

---

## Nothing is publishing

The pipeline is running and the site is not changing. Work down this list: a
story has to be gated, synthesised in three languages, pass the mechanical
guardrails, be approved by the triage or a human, and then be released.

### A story is published but its synthesis is not

The story is published; its synthesis is not. Normal for up to an hour after a
story promotes. Longer than three hours, the `published_stories_are_synthesised`
asset check goes WARN in the Dagster UI. Usual causes: the daily spend cap
(see `make health`), or a story whose guardrail retries are exhausted
(`synthesis.status = 'rejected'` ×3 — inspect `validation_report`).

### Review triage (since 2026-08-28)

An LLM reads every fresh synthesis -- all three languages in one call --
against the Stage 1 extracts and the coverage list, and records `approve` or
`raise` in `synthesis_review` (reviewer `llm:<model>`, `verdict`, reasons as
JSON in `notes`). With `UNBUBBLE_REVIEW_AUTO_PUBLISH=true` an approved story
publishes on the spot; a raised one waits for a human. **The default is
`false`**, and deliberately so: `Settings.review_auto_publish` is `False` in
`packages/core/src/unbubble_core/config.py` and `.env.example` sets it
explicitly, because a missing environment variable must never silently opt a
deployment into publishing unreviewed text. (This paragraph called `true` the
default until 2026-09-11; the code never did.) The
Telegram bot offers **only raised stories**, and the card opens with
`VORGELEGT: <reason>` and the blocking issues, so the reason is read before the
text. The mechanical guardrails still run first and still veto; the triage adds
judgement, not permission.

- `make health` prints `triage, last 24h: approved N raised M (x% raised)`.
- `python -m unbubble_pipeline.review` lists the queue with a `triage` column.
- The prompt is `prompts/review.md`; its hash is stored with every verdict,
  so a prompt change is measurable against the raise rate like any other.
- To go back to "a human approves everything": set
  `UNBUBBLE_REVIEW_AUTO_PUBLISH=false`. The triage keeps running and its notes
  keep appearing on the card; nothing publishes without a tap.
- **Candidates are triaged too.** The gate creates every promoted story as
  `candidate`; approval -- the triage's or a human's -- is what publishes it.
  A first version took its queue with `ready_only=True` (published stories
  only) and so could never publish anything new: on 28 Aug, 30 stories were
  promoted, 25 synthesised, none triaged, and the page's newest story was six
  hours old before `make health` showed anything wrong. `held` stories stay
  out; a human held them.
- A story whose review call failed is neither approved nor raised: it stays in
  the queue un-triaged and is retried next run. If every call fails the asset
  fails, like the other LLM assets.

### A raised story gets another go (2026-08-28, 18:00)

A triage raise is often transient -- a bad host, a loop -- so a story whose
current drafts were raised is synthesised again after the cooldown, at most
`MAX_RAISED_RETRIES` (2) times per prompt version; after that it stays with
the human. Retracted and held stories are never re-synthesised: those are
decisions already taken.

### Stories that are not finished are not shown (since 2026-08-28)

The API serves a story only when it is past the gate *and* has a published
synthesis **with a non-empty insight in every language**
(`routers/stories._published_stories`). On the story page an outlet's card is
shown only once its headline exists in the reader's language (or the article
is in that language); the story's article and newsroom counts still state the
full coverage. Both follow the owner's rule of 28 Aug: what is not finished is
not shown, and nothing on the page promises a translation or a summary to come. No "Zusammenfassung folgt"
pages: the feed, the front page, the balance report and the detail URL all use
the same predicate, so a story absent from the list is also absent from its
address.

### Atomic story releases

Clustering, commentary linking and synthesis write working state. The public
API does not read that state. Once all three validated syntheses are approved,
publication locks the story and creates an immutable `story_release` containing
the exact reporting articles, confirmed commentary and syntheses. The same
transaction moves `story.published_release_id` to it.

An existing story therefore remains on its previous complete release while a
replacement is built. A new story remains private until its first release. If
ingestion changes `source_revision` before publication acquires the lock, the
release is refused and the newer revision is synthesized instead. `make health`
reports a newer working revision as backlog and treats only a published story
without a release as broken public state.

---

## Re-synthesise in bulk

A prompt edit or a model change makes every published story eligible again, so
this is the one bulk operation with a franc ceiling on it by design.

### Backfilling

```
make ops ARGS="backfill --limit 20 --max-usd 2"
```

Runs the synthesis lane through the queue, capped at 20 stories and CHF 2, on
never-attempted stories first. **A prompt edit goes through this on a sample
before it reaches the corpus** — a changed prompt hash makes every published
story eligible again, and at 366 stories that is about CHF 20 per edit.

### Current generation model and providers

Production writes, reviews and revises with DeepSeek V4.1 Flash
(`deepseek-v4-1-flash-1017`) hosted by **Mistral AI (EU)** with automatic prompt
caching — the same model for extraction, synthesis and review. Embeddings use
OVHcloud (EU) BGE-M3 via its raw `/api/text2vec` endpoint, one text per request,
checked against the configured 1024 dimensions. Reranking uses Infomaniak's (CH)
Cohere-compatible endpoint with `BAAI/bge-reranker-v2-m3`, paced to the
account's 60 requests a minute. Editorial illustrations are generated via Black
Forest Labs (EU, `api.eu.bfl.ai`, `flux-3.1-image`, `mode="fast"`), screened to
45° halftone transparent WebP, and uploaded to Infomaniak Object Storage
(`unbubble-illustrations`). Earlier passages and `docs/evaluations/` record
Scaleway, OpenRouter and DeepSeek's direct API as history.

Structured calls have bounded output, schema validation, retry repair and
token accounting. Thinking is disabled for extraction and synthesis. Prompt
prefixes and conversation history are kept stable so DeepSeek's automatic
cache applies; a revision continues the writer's conversation for that reason
(decision 0013). The ledger prices each call from the provider's token and
cache-hit counts under its peak/off-peak tariff (`unbubble_core.llm.pricing`),
because the response carries no billed amount, and the synthesis lane asks the
same module before re-writing a released story in peak hours. Changing a model
or prompt version is measured against validation failures, latency, cache hits
and `llm_call.cost_usd` before any broad backfill; the spend baseline is in
`docs/evaluations/2026-09-15-synthesis-spend.md`.

Every model response is recorded in `llm_call`. `UNBUBBLE_LLM_DAILY_SPEND_CAP_USD`
protects the generation budget, while `make ops ARGS="backfill --max-usd X"`
limits an individual backfill. The release contract check exercises all three
providers before a migration or image activation.

### Guardrail lessons

- **Identifier typos are repaired, claims are not.** `blic`, `blic-romandie`,
  `tagggnes-anzeiger`, `' Blick Romandie'` were five of eight rejections in one
  run. `validation.repair_outlet_slugs` normalises an id and accepts a unique
  near-match (two edits, three for long ids); `watson-blick` -- two newsrooms in
  one field -- stays unknown. Repairs are logged as `synthesis.slugs_repaired`
  and counted in the run metadata; a model that needs many is a model to watch.
- **A lean claim stops at its sentence.** The detector's 170-character window
  ran from "der rechts gemessenen NZZ." into the next sentence and filed three
  centre titles as rechts; the sentence-based stripper then found nothing to
  remove, so the synthesis was rejected for a claim it never made. The window
  is now bounded by the sentence end as well as by the next claim.
- **Perspectives are language-checked.** One arrived in Chinese. Each
  perspective call is checked with `langid`; a wrong language gets one
  corrective retry, then the paragraph is dropped (`perspective.wrong_language`).
- **Lean claims are stripped before the retry**, not after: the retry cannot
  fix a study value, and it cost a full synthesis call per attempt.

Historical model comparisons are retained in `docs/evaluations/`. The live
model is DeepSeek V4.1 Flash (`deepseek-v4-1-flash-1017`) via Mistral AI (EU);
provider-specific experiments must not be copied into the production
environment without a fresh contract check and cost/latency comparison.
Repetition, language, outlet-id, and schema guardrails remain active regardless
of model choice.

---

## Restore from backup

Backup sets are timestamped directories holding `application.dump`,
`dagster.dump`, `umami.dump` and `SHA256SUMS`, encrypted at rest in the rclone
crypt remote. Restore verifies that checksum file before touching a database.

    make restore SET=backups/20260910T021700Z        # a set already on disk
    make prod-restore SET=backups/20260910T021700Z   # on the VPS, interactive
    make restore-drill                               # newest remote set, timed

`restore-drill` is the Phase 6 acceptance criterion made runnable: it pulls the
newest set out of object storage and restores it here, timed. Run it on a
scratch box, not on anything serving readers.

What the restore does, and why each part is there:

- **Refuses to start while a Dagster run container is alive.** Run workers are
  standalone containers, not compose services, so stopping the services does
  not reach them. One still writing during `dropdb` leaves a database that is
  neither the backup nor what preceded it.
- **Loads each dump in a single transaction.** A failure leaves the freshly
  created database empty rather than half-loaded, because an empty database is
  obviously broken and a half-loaded one looks like data.
- **Leaves the stack down if it fails.** Only a clean restore restarts the
  services. The alternative is serving a half-restored database to readers.

Qdrant is not in the backup. Vectors are derived; rebuild them with the
embedding backfill after the databases are back.

---

## Work on a copy of production

Reproducing a defect from an empty local database means running the pipeline
for hours to rebuild a week of crawled text, embeddings and reranker scores.
Copy the state instead:

    make sync-prod-db                       # application DB only
    make sync-prod-db ARGS="--with-vectors" # plus the Qdrant collection

The target dumps production's application database over SSH, verifies the
dump by a full read, drops and recreates the local database, restores it, and
runs the migrations of your checkout, so a branch that is ahead of production
runs against its own schema. `--with-vectors` takes a Qdrant snapshot on the
VPS, copies it over and restores it into the local Qdrant; without it the
embed asset rebuilds vectors as it always did. Dagster's run history and
Umami's analytics stay on the server. The script refuses to run in a checkout
that is not `UNBUBBLE_ENVIRONMENT=local`. Dumps land in `backups/prod-sync/`,
the last three kept.

The pair-score cache comes along, so a replay of the clustering over the
synced window costs almost no model calls:

    uv run python -m unbubble_pipeline.experiments.replay_tracking --days 10

---

## Two stories are one event

Since decision 0011 an article is assigned to exactly one story, so new
duplicates should not form. Two live stories about one event can still exist
-- the pre-tracking corpus held 44 such pairs -- and joining them is an
operator's call, one pair at a time, with a reason:

    make ops ARGS="merges"                              # pairs sharing >= 50% of the smaller
    make ops ARGS="merge <newer-slug> <older-slug> --note 'same bus crash'"

The newer story is folded into the older one. It keeps its row, its slug and
its releases; its status becomes `merged`, its page answers with the keeper
and the browser is sent to the keeper's URL with a permanent redirect, and it
leaves every listing. The keeper gains the missing articles through the
ordinary revision path, so it is re-synthesised and re-released with the
wider coverage rather than patched. Merging the other way round is refused:
readers keep the URL that has been shared longest.

---

## Link follow-up stories

`story_gate` records, as it founds a story, which earlier story it is a new
step of (decision 0028). Stories founded before that code ran are linked from
the same stored verdicts, with no model call:

    make ops ARGS="link-follow-ups"            # dry run: prints each link, writes nothing
    make ops ARGS="link-follow-ups --apply"

On production, after the migration has run:

    ssh -i ~/.ssh/unbubble-prod ubuntu@$PROD_HOST 'cd /opt/unbubble && \
      docker compose --env-file .env -f docker-compose.yml exec -T dagster-webserver \
      uv run --no-sync python -m unbubble_pipeline.ops link-follow-ups'          # then --apply

The default start is 2026-10-01 06:25 UTC, when check B began storing
verdicts; `--since` takes another ISO time. A story that already has its link
is left alone, so a second run writes nothing. The dry run lists each link
with both stories' status: a link to a candidate is shown once it publishes,
and one whose follow-up was merged into its predecessor is not shown at all.

---

## Drop a source

Removing an outlet from `seeds/outlets.yaml` stops the next poll and nothing
else -- the seed loader never deletes, because an outlet row is referenced by
every article. Their text stays in `article_content` until retention catches
up, and their rows stay for good. When a source is dropped to respect a
publisher's wish, that is not enough:

    make ops ARGS="purge-outlet <slug>"            # dry run, counts what goes
    make ops ARGS="purge-outlet <slug> --apply"

It refuses while a published story still cites the outlet; retract or reprune
those first. Qdrant is not touched -- vectors are derived, so a rebuild drops
them.

**Order matters: deploy the seed removal first, then purge.** The other way
round, the next scheduled ingest re-adds the articles between the purge and
the deploy.

`schaffhauser-az`, dropped on 2026-09-10, is the worked example: out of the
seeds, purged locally, and verified gone from production on 2026-09-12 --
no outlet row, no articles, no full texts, no feed, and no orphaned vectors.
[`legal.md`](legal.md) 2.1 says why it was dropped.

---

## One article stored twice

An article row is stored under `unbubble_pipeline.ingest.article_key`, and two
discoveries of one article are recognised as one only if they produce the
same key. When a publisher turns out to reach one article through several
addresses, the rule for it goes into `article_key`, and the rows already
stored under the old addresses are then brought in line:

    make ops ARGS="dedupe-articles"                   # dry run: runs, prints, rolls back
    make ops ARGS="dedupe-articles --apply"

On production, from the operator's machine (`make ops` targets the local
stack; `PROD_HOST` is the one in `.make.local`):

    ssh -i ~/.ssh/unbubble-prod ubuntu@$PROD_HOST 'cd /opt/unbubble && \
      docker compose --env-file .env -f docker-compose.yml exec -T dagster-webserver \
      uv run --no-sync python -m unbubble_pipeline.ops dedupe-articles'          # then --apply

Every row moves to its key; rows sharing a key become one. The kept copy is
the one the public pages already cite, and takes over what only the other
knew (teaser, image, full text, Stage 1 extraction). Stories keep their rows,
slugs, syntheses and published releases; a release that cited both copies
cites the article once, and one that cited only the discarded copy cites the
kept one. A story that held only the discarded copy while another live story
holds the kept one loses the member from its working set -- an article
belongs to one story -- and is named in the output. The discarded copies'
vectors are dropped from Qdrant after the commit. `--outlet <slug>` limits the
pass to one outlet. Running it twice changes nothing the second time.

**Deploy the key rule first, then apply.** In between, an RSS item can still
arrive under the old address and form a new copy, which the pass folds too.

Le Temps is the worked example. Its RSS links to `/articles/<slug>`, its
sitemap to the section path, and both 308 to the section the article sits in
now. Measured on production on 2026-09-29: 643 of the 1,283 Le Temps rows of
the preceding fortnight were a second copy of another row, and 381 published
stories listed a Le Temps article twice. A rehearsal on a production copy
folded 732 rows in 40 seconds and changed nothing on a second run. No other
outlet reaches its articles through two feeds' worth of addresses. The 47
other rows of that fortnight whose redirect landed where another row's did
are a different thing: Blick, watson and SRF re-slugging an edited headline,
live tickers whose items all redirect to one page, and Weltwoche sending
removed articles to its front page. Only the first is one article twice, and
no URL shape tells it apart from the other two.

---

## Telegram asks for approval it should not need

Production runs `UNBUBBLE_RELEASE_POLICY=private_alpha` with
`UNBUBBLE_REVIEW_AUTO_PUBLISH=true`, so stories publish without a human and the
bot queues nothing. An approval card arriving anyway almost certainly came from
a **developer machine**, not from the VPS.

A local checkout's `.env` carries the same `UNBUBBLE_TELEGRAM_BOT_TOKEN` and the
same chat id, and usually sets neither policy variable. Both then fall back to
their fail-closed defaults -- `release_policy="reviewed"`,
`review_auto_publish=False`, which exist so that a missing variable can never
silently opt a deployment into publishing -- and the local stack queues every
ready story it has. Confirm which side is asking by comparing the two:

    docker compose ... exec -T dagster-code python -c "from unbubble_core.config import get_settings as g; s=g(); print(s.release_policy, s.review_auto_publish)"

**The sharper problem is that two bots cannot share one token.** Telegram allows
a single `getUpdates` consumer, so whenever a local `review-bot` runs, both it
and production log `409 Conflict` every poll and production's bot goes deaf: it
still sends cards, but taps on them may never reach it. Stop the local one:

    docker stop unbubble-review-bot-1

Production recovers within one poll interval. A 409 with no local bot running
means a webhook is set instead; check with `getWebhookInfo` and delete it.

The durable fix is a separate bot token for development, so a laptop can never
speak on production's behalf.

---

## Preview images have no credits

A preview image is only shown when the publisher's page states a credit we can
read, because the photograph is usually the agency's work rather than the
outlet's and an unattributed one on a page about several newsrooms is the thing
this product must not be doing (`unbubble_pipeline.crawl.credit`). The credit
can only be read from the article page, and the page is not kept, so it is
captured at fetch time and nowhere else.

An article fetched before that capture existed can never get a credit back
short of fetching its page again, so a new field read from the page must be
filled by the fetch from the day it ships, not by a later crawl.

Expect roughly a third of article pages to yield a credit and four in five
*stories* to keep a picture: a story has several members and the API takes the
first one that can be credited
([`evaluations/2026-09-12-image-credit-availability.md`](evaluations/2026-09-12-image-credit-availability.md)).
A story where no member states a credit shows the branded panel, which is the
intended outcome and not a fault to chase.

---

## Filter a topic out

`story_gate` refuses a cluster when at least half its member URLs sit in a
sport section (`unbubble_core.topics`, the publisher's own path segment --
`/sport/`, `/fussball/`, `/calcio/` ...). It is counted as `sport_filtered` in
the run metadata.

---

## Keys and environment

The Public AI key that was exposed earlier must be rotated by the owner; the
pipeline reads `OPENAI_API_KEY` from `.env` and picks it up on the next run.
Every `OPENAI_*` or explicitly aliased variable must also appear in the compose
`x-python-env` anchor — `tests/test_env_anchor.py` enforces it, because a
variable that reaches the host and not the containers is how the containers ran
a different model from the host for a day.

---

## Disk and growth

Nothing in the hourly path fails fast on a full disk; it fails inside a run,
mid-write. Three guards, added 2026-08-27 after a prod-readiness audit found
none of them:

- **Log rotation.** Every compose service carries `logging: *logging`
  (json-file, 3 × 20 MB). Docker's default rotates nothing, and the Dagster
  daemon alone logs a monitoring line a minute.
- **Image pruning.** `make deploy` keeps `latest`, the deployed SHA and the two
  newest tags before it per `ghcr.io/unbubble/*` repository and removes the
  rest. Each deploy would otherwise leave ~3 GB behind. Only our repositories
  are touched; there is deliberately no global `docker system prune`.
- **Disk in `make health`.** A `disk` line reports free space and raises a
  problem below 10 % or 5 GiB, which `ops-monitor` turns into a Telegram
  alert. Inside the container the host root is mounted read-only at
  `/hostfs` and `UNBUBBLE_DISK_PATH` points there; host-side `make health`
  measures `/`.

What still grows unbounded, and why that is fine for now: Dagster's run and
event tables (`unbubble_dagster`, ~30 MB per 220 runs, so months per GB) and
`llm_call` (one row per model call). Revisit when either passes a gigabyte.

---

## Failure drills

Two faults were injected on the live stack, because they are the two a VPS
will actually produce in an unattended month:

- **A run container dies mid-step** (`docker kill` on the synthesise run's
  container, standing in for an OOM or a host fault). Run monitoring marked
  the run `FAILURE` within 60 seconds — the `DockerRunLauncher` health check
  doing what the old launcher never could — and a fresh run through the queue
  completed normally. This is the exact fault that silently held all four
  slots for four days before the launcher was swapped.
- **The LLM provider is unreachable** (`OPENAI_API_BASE_URL` pointed at a
  closed port, `dagster job execute` in a throwaway container). `extract_article`
  and `translate_headlines` raised *"all N calls failed and nothing was
  produced. This is an outage, not a bad batch"*; the run ended `FAILURE`.
  Nothing was lost: the articles keep `extraction IS NULL` and were picked up
  by the next healthy run. Provider errors are recorded in `llm_call` and are
  *not* dead-lettered in either stage — the dead-letter queue is for output a
  human must review, and an outage would otherwise bury it.

To repeat the second drill without touching the running stack:

    docker compose run --rm --no-deps -T -e OPENAI_API_BASE_URL=http://127.0.0.1:9/v1 \
      -e UNBUBBLE_LLM_API_BASE=http://127.0.0.1:9/v1 dagster-code \
      uv run --no-sync dagster job execute -m unbubble_pipeline.definitions -j synthesis_backfill

---

## Purge a file from history

Two files were tracked that should never have been: a 12.4 MB dump of scraped
article bodies (`tools/embedding-benchmark/corpus_bodies.json`, added
2026-08-24) and an unreferenced 220 KB design reference
(`design_template.webp`). Both are untracked and git-ignored as of 2026-09-11,
but `.gitignore` never untracks and `git rm --cached` never rewrites history:
the blobs are still in every commit since they were added. The corpus one is
the reason this matters — full article text in a public repository contradicts
the two-store rule the product is built on.

**Done on 2026-09-11.** History went from 32 MB to 2.5 MB, all 212 commits on
`main` kept their messages, authors and dates, and the only difference in any
tree on any branch was the two removed paths, checked against a bundle of the
old state. `main`, `phase-0-walking-skeleton` and `pre-publication-hygiene` were
force-pushed; the two open Dependabot branches were pushed rewritten and GitHub
then dropped them when their pull requests became unmergeable, which is the
expected outcome and costs nothing — Dependabot reopens them.

Two things that needed checking and turned out fine. The VPS holds its own
repository at `/opt/unbubble`, but a release ships a **complete** bundle
(`fetch-depth: 0`, `git bundle create unbubble.bundle HEAD`) and fetches one
SHA out of it, so a rewritten history costs it nothing: it simply gains a second
disconnected history. And the merged pull requests keep their diff pages while
their commits become unreachable.

The one residue: GitHub does not garbage-collect promptly, so the old blob may
stay fetchable by its SHA for a while. Accepted deliberately — the repository
was private throughout and the alternative was recreating the remote.

The procedure, for the next time a file has to leave history. `git filter-repo`
refuses to run on a dirty working tree, and the rewrite gives every commit a new
SHA, so this is one deliberate operation rather than something to fit around
other work. **Sync every local branch to its remote first**: a local branch that
is behind, force-pushed after the rewrite, silently destroys the commits it was
missing. Here `main` was 29 commits behind and `phase-0-walking-skeleton` was 14
commits *ahead* of its remote, so the remote's tip was pushed rather than the
local one.

```sh
# 1. Clean tree, every branch you care about committed and pushed.
git status --short            # must be empty

# 2. A bundle of everything, in case the rewrite needs undoing.
git bundle create ../unbubble-pre-purge.bundle --all

# 3. The rewrite itself, across every ref at once.
git filter-repo --invert-paths \
  --path tools/embedding-benchmark/corpus_bodies.json \
  --path design_template.webp

# 4. Check before pushing: this must print nothing.
git rev-list --objects --all | grep -E 'corpus_bodies|design_template'

# 5. filter-repo drops the remote on purpose. Put it back and force-push
#    every branch. Every existing clone is now incompatible and must be
#    re-cloned -- including the one on the VPS if it has one.
git remote add origin git@github.com:joelbarmettlerUZH/perspekt.git
git push --force --all origin
git push --force --tags origin
```

Then delete the five open Dependabot branches on the remote rather than
rewriting them; Dependabot recreates them against the new history on its next
run. The merged PR #5 keeps its diff page but its commits become unreachable.

One caveat worth knowing before relying on this for the corpus file: GitHub does
not garbage-collect unreachable objects promptly, so the old blob can stay
fetchable by its SHA after the force-push. If it has to be provably gone,
delete and recreate the remote repository (it is private and pre-launch, so the
cost is the merged PR and the Dependabot branches), or open a GitHub support
request to run the collection.
