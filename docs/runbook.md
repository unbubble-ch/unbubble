# Runbook

How to operate the pipeline. Everything here was needed at least once during
the week of 23–27 August 2026, when the scheduler sat wedged for four days
while every container reported healthy. Read CLAUDE.md 5 (Deployment) for the
reasoning; this page is the commands.

## The one rule

**Never run `dagster asset materialize` on the host against the production
database.** It bypasses the run queue, so it neither respects the concurrency
limits nor shows in the run history — and it keeps every freshness metric green
while the schedule is dead. Use `make ops ARGS="backfill ..."` or
`dagster job launch`, which go through the queue.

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

## The two lanes

| job | schedule (Europe/Zurich) | what | lane tag |
|---|---|---|---|
| `ingest` | `:07` and `:37` | feeds → full text → embed → cluster → gate → commentary | `unbubble/queue=ingest` |
| `synthesise` | `:12` | Stage 1 extraction, headline gaps, Stage 2 synthesis | `unbubble/queue=hourly` |
| `synthesis_backfill` | manual | the synthesis lane with a story limit and a franc ceiling | `unbubble/queue=hourly` |
| `hourly_pipeline` | manual | everything in one run | both |
| `retention` | `03:30` | purge full text past 30 days | — |

Each lane tag is limited to one run at a time (`dagster.yaml`,
`tag_concurrency_limits`), and each schedule skips its tick while a run on its
lane is in flight (`jobs.skip_while_running`). So a slow run delays the next
tick; it never stacks runs.

## Deploying

```
make deploy
```

Builds `api`, `web` and the pipeline image tagged with the git SHA (`-dirty` if
the tree has uncommitted changes), **cancels in-flight runs**, recreates the
stack, and fails unless `dagster-code` and `api` report that SHA. Plain
`docker compose up -d` does not rebuild and is how three containers ran a
two-day-old image; do not use it for code changes.

Roll back: `IMAGE_TAG=<previous sha> docker compose up -d`.

## The queue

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

## Backfilling

```
make ops ARGS="backfill --limit 20 --max-usd 2"
```

Runs the synthesis lane through the queue, capped at 20 stories and CHF 2, on
never-attempted stories first. **A prompt edit goes through this on a sample
before it reaches the corpus** — a changed prompt hash makes every published
story eligible again, and at 366 stories that is about CHF 20 per edit.

## When a page says "Zusammenfassung folgt"

The story is published; its synthesis is not. Normal for up to an hour after a
story promotes. Longer than three hours, the `published_stories_are_synthesised`
asset check goes WARN in the Dagster UI. Usual causes: the daily spend cap
(see `make health`), or a story whose guardrail retries are exhausted
(`synthesis.status = 'rejected'` ×3 — inspect `validation_report`).

## Keys

The Public AI key that was exposed earlier must be rotated by the owner; the
pipeline reads `OPENAI_API_KEY` from `.env` and picks it up on the next run.
Every `OPENAI_*` or explicitly aliased variable must also appear in the compose
`x-python-env` anchor — `tests/test_env_anchor.py` enforces it, because a
variable that reaches the host and not the containers is how the containers ran
a different model from the host for a day.

## Disk and growth (the weeks-scale failures)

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

## Failure drills (run 2026-08-27, repeat after any launcher or lane change)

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

## Review triage (since 2026-08-28)

An LLM reads every fresh synthesis -- all three languages in one call --
against the Stage 1 extracts and the coverage list, and records `approve` or
`raise` in `synthesis_review` (reviewer `llm:<model>`, `verdict`, reasons as
JSON in `notes`). With `UNBUBBLE_REVIEW_AUTO_PUBLISH=true` (the default) an
approved story publishes on the spot; a raised one waits for a human. The
Telegram bot offers **only raised stories**, and the card opens with
`VORGELEGT: <reason>` and the blocking issues, so the reason is read before the
text. The mechanical guardrails still run first and still veto; the triage adds
judgement, not permission.

- `make health` prints `triage, last 24h: approved N raised M (x% raised)`.
- `python -m unbubble_pipeline.review` lists the queue with a `triage` column.
- The prompt is `prompts/review_v1.md`; its hash is stored with every verdict,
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

## Costs are in USD (since 2026-08-28)

Models are reached through OpenRouter, which bills in dollars and returns the
exact figure on every response (`usage.cost`). The ledger column is
`llm_call.cost_usd`, the cap is `UNBUBBLE_LLM_DAILY_SPEND_CAP_USD` (the old
`..._CHF` name still works), and `make ops ARGS="backfill --max-usd X"`. Rows
before 28 Aug were computed from the CHF rate table and are carried unchanged
-- treat them as dollars within a few percent. `pricing.RATES` is now only the
fallback for gateways that report no cost.

## Sport is filtered (since 2026-08-28)

`story_gate` refuses a cluster when at least half its member URLs sit in a
sport section (`unbubble_core.topics`, the publisher's own path segment --
`/sport/`, `/fussball/`, `/calcio/` ...). It is counted as `sport_filtered` in
the run metadata. Stories published before the rule existed can be retracted
in one pass:

    make ops ARGS="retract-topic sport"          # dry run, lists them
    make ops ARGS="retract-topic sport --apply"

## Stories that are not finished are not shown (since 2026-08-28)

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

## OpenRouter routing (learned 2026-08-28)

OpenRouter routes each call to the cheapest host by default, and hosts differ
wildly: the same synthesis-schema call answered in 4 s on one, 18 s on another,
and on a third trickled tokens for 35+ minutes -- a read timeout never fires
while bytes keep arriving. Two guards in `LlmClient`, both on by default:

- `provider.require_parameters: true` -- only hosts that implement every
  parameter we send, above all the JSON-schema response format.
- `max_tokens` on every structured call (`UNBUBBLE_LLM_MAX_OUTPUT_TOKENS`,
  default 4000) -- the only clock that bounds a runaway generation.

`UNBUBBLE_LLM_OPENROUTER_PROVIDER_SORT=throughput` is the lever if the lane
still does not fit its hour; it costs ~2.5x per call on this model, still far
under the previous one. Extraction and triage run `llm_concurrency` calls
abreast, so per-call latency is wall-clock, not throughput.

## Cancelling a run must stop its container (learned 2026-08-28)

`report_run_canceled` writes a status; it stops nothing. Under the
`DockerRunLauncher` that left two run containers alive for an hour after their
runs read CANCELED -- still calling the model, still holding database
transactions. `ops cancel-in-flight` now terminates through the launcher (which
stops the container) and only *marks* runs that never had a worker. Run
containers carry the label `unbubble.run=1`, and `make deploy` stops anything
still carrying it before migrating. To look for stragglers by hand:

    docker ps -f label=unbubble.run

A container here whose run is terminal in Dagster is a leak: `docker stop` it.

## Model: GLM 5.3 flash (since 2026-08-28)

`OPENAI_MODEL_NAME=z-ai/glm-5.3-flash` through OpenRouter. What the switch
taught, each a setting now:

- **Reasoning cannot be disabled** on this endpoint ("Reasoning is mandatory");
  `UNBUBBLE_LLM_REASONING=low` sends `reasoning.effort` instead. Hosts differ in
  how far they honour it (0 to ~700 reasoning tokens on the same call).
- **Sampling** follows Z.ai's advice -- temperature 1.0, top_p 1.0 -- via the
  `glm` profile (`UNBUBBLE_LLM_SAMPLING_PROFILE=auto` picks it from the model
  name) and overrides the call sites' temperatures.
- **Together is excluded** (`UNBUBBLE_LLM_OPENROUTER_PROVIDER_IGNORE=["together"]`):
  it returned the literal `{"text": "..."}` in two of three probes. The
  `ArticlePerspective` schema now also refuses placeholder text, so any host
  doing this fails the schema retry instead of producing an empty card.
- **Wafer and DigitalOcean are excluded too.** In the first live run they took
  most perspective calls, ignored `reasoning.effort` and billed 2 000-6 500
  reasoning tokens per call at 60-100 s -- $0.0015 against $0.0002 on
  Cloudflare, Parasail, Reka, Modal and DeepInfra, which answer in 7-9 s.
  Check `llm_call.provider` after any model change; the ignore list is where
  a misbehaving host goes.
- Measured per call with a realistic perspective prompt: $0.00025-0.0007,
  0.9-27 s depending on host. The structured-output-capable hosts price at
  $0.15 / $0.50 per million; the $0.075 hosts do not support JSON schema.

## Guardrail lessons from the first GLM runs (2026-08-28)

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

## Model A/B of 2026-08-28 11:00 (same stories, nothing persisted)

Synthesise + triage the same raised stories under each configuration, roll
back, compare the triage verdict, blocking issues, cost and wall-clock:

| variant | verdicts | cost / story | s / story | what the triage saw |
|---|---|---|---|---|
| GLM 5.3 flash, T=1.0 | raise, raise | $0.055 | 297 | truncated sentences, CJK fragments, repetition |
| GLM 5.3 flash, T=0.2 | raise, raise | $0.019 | 180 | fewer issues; still truncation, a missing newsroom |
| Qwen 3.5 flash | no output | – | – | `-inf` / `-1.0` in place of the JSON object |
| **DeepSeek v4 flash** (base route, reasoning off, OpenInference excluded) | **approve, approve** | **$0.011** | **78** | none |

DeepSeek v4 flash is the model from here (`OPENAI_MODEL_NAME=deepseek/deepseek-v4-flash`,
`UNBUBBLE_LLM_REASONING=off`). The `-0731` route tried in the morning was a
different set of hosts, one of which returned empty bodies; the base route did
not, and the empty-body host stays on the ignore list regardless.

## Repetition loops (2026-08-28, 17:30)

A cheap host (AtlasCloud, fp4) made DeepSeek write perspectives twice over.
The old length cap then made it worse: the schema retry, told only "too
long", returned the same loop cut off mid-sentence, which passed. Now a
repeated sentence fails the `ArticlePerspective` schema by name (so the
retry rewrites), a second loop drops the paragraph, and a repeated sentence
in `insight` or `shared_facts` fails the synthesis. AtlasCloud is on the
ignore list -- as `atlas-cloud`: the ignore/order lists take OpenRouter's provider
*slugs* (`GET /api/v1/providers`), not display names. `atlascloud` and
`openinference` silently matched nothing for an afternoon; `open-inference` and
`atlas-cloud` are the real ones. **New stories first:** both the synthesis selection and the
triage put `candidate` stories ahead of everything else, and the triage cuts
its batch *after* removing already-judged stories -- before that, ~150
already-raised stories filled every batch and the day's new stories never
reached the triage.

## A raised story gets another go (2026-08-28, 18:00)

A triage raise is often transient -- a bad host, a loop -- so a story whose
current drafts were raised is synthesised again after the cooldown, at most
`MAX_RAISED_RETRIES` (2) times per prompt version; after that it stays with
the human. Retracted and held stories are never re-synthesised: those are
decisions already taken.
