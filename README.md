# unbubble.ch

A Swiss news perspective platform. unbubble ingests articles from a
hand-selected set of Swiss outlets across all three language regions, clusters
articles about the same event into stories, and generates a trilingual
comparison of how different newsrooms frame the topic.

Every outlet carries a political-lean label from published academic research
(fög, University of Zurich) with its citation, plus ownership and paywall
information. The product's job is to give readers perspective across political
and language bubbles and to send them to the original articles.

This file is how to run the thing. The reasoning behind it is split by
subject: [`docs/product.md`](docs/product.md) for what unbubble is and what its
pages must do, [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for how the
pipeline and the data model work, [`docs/legal.md`](docs/legal.md) for the
Swiss copyright reasoning that shapes both, and
[`docs/sources.md`](docs/sources.md) for the outlets and their ratings.
Production operations are in [`docs/runbook.md`](docs/runbook.md) and
[`docs/deployment.md`](docs/deployment.md);
[`CONTRIBUTING.md`](CONTRIBUTING.md) is how to get a working checkout.

## Three rules that shape the code

1. **Drive readers to articles, never replace them.** The synthesis explains
   differences in coverage. Outbound links are the primary action on every
   story page.
2. **Never judge, always attribute.** unbubble never calls an outlet left or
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
docs/                 The reasoning, split by subject
docs/decisions/       Numbered, append-only decision records
docs/evaluations/     Dated measurements, audits and benchmarks
openapi.json          The committed API contract; CI fails if it goes stale
```

The end-to-end typing chain is
`SQLAlchemy -> Pydantic -> OpenAPI -> hey-api -> Pinia Colada -> Nuxt UI`.
A backend schema change that is not propagated breaks the frontend build on
purpose.

## Requirements

- [uv](https://docs.astral.sh/uv/) (Python 3.12 is fetched automatically)
- Node 26 (`.nvmrc`) and the pnpm version pinned in `package.json`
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

## Static analysis (SonarQube, local and offline)

```bash
make sonar-pull   # once, and the only step that needs a network
make sonar-up     # start the server, generate credentials, mint a token
make sonar        # run the tests for coverage, then analyse
```

Then <http://localhost:9001/dashboard?id=unbubble>.

SonarQube Community Build is open source (LGPL v3) and the instance here runs
entirely on this machine: the analysers for Python, TypeScript, Vue, CSS,
Docker, YAML and shell ship inside the server image, the scanner fetches them
from that server rather than from Sonar, and both phone-home paths (telemetry
and the marketplace update centre) are off in
`deploy/sonarqube/docker-compose.yml`. Once the three images are pulled,
nothing in this loop touches the internet.

One host setting is needed, because the kernel does not namespace it and so
Compose cannot set it for us:

```bash
echo 'vm.max_map_count=524288' | sudo tee /etc/sysctl.d/99-sonarqube.conf
sudo sysctl --system
```

`make sonar-up` refuses to start without it, rather than leaving the embedded
Elasticsearch to restart forever with the reason buried in its own log.

## Running the whole stack locally

```bash
make stack          # everything except Caddy, ports published on loopback
make stack-logs     # follow the pipeline
make ingest-status  # feed health, article counts, staleness warnings
```

`make stack` runs the same images and the same Compose file that a server
would, minus Caddy — which exists only to terminate TLS for real hostnames.
Schedules are `RUNNING` by default, so the pipeline starts working on its own.

## Where the project actually is

**The pipeline runs unattended in production.** Ingestion, full-text retrieval
where permitted, embeddings, clustering, story gating, extraction, framing,
synthesis, LLM review triage and release all run on a schedule in Dagster on
one VPS, serving [unbubble.ch](https://unbubble.ch). The phase-by-phase record,
including what each phase changed relative to the original plan, is in
[`docs/project-status.md`](docs/project-status.md); Phases 5 to 11 and the
measured running costs are in
[`docs/roadmap.md`](docs/roadmap.md).

The launch set is **16 outlets across 14 newsrooms and 12 owners** — 9 German,
5 French, 2 Italian — read through 42 configured RSS feeds and sitemaps. Every
row, with the probe that verified it, is in `seeds/`.
[`docs/decisions/0005`](docs/decisions/0005-ingestion-sources.md) explains how
each outlet is ingested and why, including three robots.txt findings that bear
directly on the project's legal posture. Sitemaps turned out to be a **primary**
ingestion path rather than a fallback for the weeklies, and of the eleven feed URLs guessed in the original
handover only five worked: every replacement came from the site itself, through
`<link rel="alternate">`, a `Sitemap:` line, or publisher documentation. Never
add a source by assuming a feed path.

Two things remain deliberately unfinished:

- **No external error-tracking backend is enabled.** The Sentry hooks exist and
  no-op without a DSN; operational failures are currently visible through
  Dagster, `make health`, `ops-monitor` and Telegram alerts. Choosing between
  self-hosted GlitchTip and the Sentry free tier is still open.
- **Eight of the sixteen outlets carry no measured `left_right` value**, because
  fög's positioning study measured no Italian-language title, and the cited
  update covers 61 votes from 2018 to 2025 across 23 established titles. Those eight carry an `unbubble_editorial` side
  with deliberately no number, and the seed rows say so in as many words. An
  invented figure on the fög scale would be indistinguishable from a measured
  one in every query that read it, which is the failure this product cannot
  afford.

## License

This repository is source-available under the Functional Source License,
Version 1.1, ALv2 Future License (`FSL-1.1-ALv2`), which converts to Apache
License 2.0 two years after each version is made available. See
[`LICENSE.md`](LICENSE.md) for the full terms.

Bundled typefaces in `apps/web/server/assets/fonts/` (Newsreader and Schibsted
Grotesk) are licensed separately under the SIL Open Font License 1.1; see
[`apps/web/server/assets/fonts/OFL.txt`](apps/web/server/assets/fonts/OFL.txt).
