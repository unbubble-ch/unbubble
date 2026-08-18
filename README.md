# perspekt.ch

A Swiss news perspective platform. perspekt ingests articles from a
hand-selected set of Swiss outlets across all three language regions, clusters
articles about the same event into stories, and generates a trilingual
comparison of how different newsrooms frame the topic.

Every outlet carries a political-lean label from published academic research
(fög, University of Zurich) with its citation, plus ownership and paywall
information. The product's job is to give readers perspective across political
and language bubbles and to send them to the original articles.

The full product vision, legal reasoning and phase plan are in
[`CLAUDE.md`](CLAUDE.md). This file is how to run the thing.

## Three rules that shape the code

1. **Drive readers to articles, never replace them.** The synthesis explains
   differences in coverage. Outbound links are the primary action on every
   story page.
2. **Never judge, always attribute.** perspekt never calls an outlet left or
   right in its own voice. The study says it, with a citation, and the AI output
   describes framing differences and renders no verdict.
3. **Process, do not republish.** Full article text lives in `article_content`,
   which has no Pydantic schema and no API code path, and is purged on a
   retention schedule. This is a structural property a lawyer can verify in the
   schema — and a test fails the build if anyone breaks it.

## Layout

```
packages/core         SQLAlchemy models, display-safe schemas, LLM gateway, seeding
services/api          FastAPI read API (display-safe responses only)
services/pipeline     Dagster assets: ingest -> cluster -> gate -> synthesise
apps/web              Nuxt 4 frontend, trilingual, DE/FR/IT
prompts/              Versioned prompt files; their hash is stored per synthesis
seeds/                Owners, newsrooms, outlets, feeds and ratings as YAML
deploy/               Caddy, Dagster and ops scripts
docs/decisions/       Decision records
openapi.json          The committed API contract; CI fails if it goes stale
```

The end-to-end typing chain is
`SQLAlchemy -> Pydantic -> OpenAPI -> hey-api -> Pinia Colada -> Nuxt UI`.
A backend schema change that is not propagated breaks the frontend build on
purpose.

## Requirements

- [uv](https://docs.astral.sh/uv/) (Python 3.12 is fetched automatically)
- Node 22 and pnpm 10
- Docker with Compose

## Getting started

```bash
make install     # uv sync + pnpm install
make bootstrap   # start Postgres and Qdrant, migrate, load the seed data
```

Then, in separate terminals:

```bash
make api         # http://localhost:8000/docs
make web         # http://localhost:3000/de
make dagster     # http://localhost:3000 -> Dagster UI (uses .dagster_home/)
```

`make help` lists every task.

## Working on it

```bash
make check       # lint, typecheck, tests and migration drift -- what CI runs
make fmt         # format Python and fix lint, both languages
make client      # regenerate openapi.json and the typed frontend client
make migration m="add vote entity"
```

After changing an API schema, run `make client` and commit both `openapi.json`
and `apps/web/app/client/`. CI checks that they match the code.

## Where the project actually is

Phase 0 is done: the monorepo, the schema, the seed data, the deployment stack
and the quality gates all exist and run.

The pipeline is scaffolded through to synthesis, but only `rss_poll` and
`retention_purge` are implemented. The other assets log that they are not
implemented yet and return zero, so the DAG runs end to end without pretending
to work. Each one names the phase it belongs to in its docstring.

Two things are deliberately unfinished and must not be treated as done:

- **Feed URLs are unverified.** Every entry in `seeds/outlets.yaml` is marked
  `verified: false` and is seeded **inactive**, so nothing polls a guessed URL.
  Phase 1 confirms each feed and each outlet's robots.txt, then flips the flag.
- **The embedding model is not chosen.** See
  [`docs/decisions/0002`](docs/decisions/0002-embedding-model.md). The benchmark
  described there runs before any clustering code is written.

Two outlets in the launch set (Tages-Anzeiger, Le Temps) have no `left_right`
rating seeded, because the hand-over document describes their leaning in prose
but gives no measured fög value. An unsourced badge is precisely what this
product must never ship, so they carry no rating until the number is read off
the study.
