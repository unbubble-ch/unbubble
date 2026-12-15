<p align="center">
  <a href="https://unbubble.ch">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme-header-dark.svg">
      <source media="(prefers-color-scheme: light)" srcset="docs/assets/readme-header-light.svg">
      <img alt="unbubble.ch — Swiss news perspective platform" src="docs/assets/readme-header-light.svg" width="100%">
    </picture>
  </a>
</p>

<p align="center">
  <a href="https://unbubble.ch"><img src="https://img.shields.io/badge/live-unbubble.ch-161513?style=flat-square" alt="Live site"></a>
  <a href="https://github.com/unbubble-ch/unbubble/actions/workflows/release.yml"><img src="https://img.shields.io/github/actions/workflow/status/unbubble-ch/unbubble/release.yml?branch=main&style=flat-square&label=build%20%26%20deploy&color=161513" alt="Build and deploy"></a>
  <a href="LICENSE.md"><img src="https://img.shields.io/badge/license-FSL--1.1--ALv2-F5E15A?style=flat-square&labelColor=161513" alt="License: FSL-1.1-ALv2"></a>
  <img src="https://img.shields.io/badge/languages-DE%20·%20FR%20·%20IT-5E5B54?style=flat-square" alt="Languages: DE, FR, IT">
  <img src="https://img.shields.io/badge/stack-Python%203.12%20·%20FastAPI%20·%20Dagster%20·%20Nuxt%204-5E5B54?style=flat-square" alt="Stack">
</p>

<p align="center">
  <a href="https://unbubble.ch">Live site</a> ·
  <a href="https://unbubble.ch/de/methodik">Methodology</a> ·
  <a href="https://unbubble.ch/de/ai">AI transparency &amp; prompts</a> ·
  <a href="CONTRIBUTING.md">Contributing</a> ·
  <a href="SECURITY.md">Security</a>
</p>

---

**unbubble.ch** is a trilingual Swiss news perspective platform. It ingests articles from a hand-selected set of Swiss outlets across all three language regions, clusters coverage of the same event into stories, and publishes a German, French and Italian comparison of how different newsrooms frame the topic.

Every outlet carries political-lean and quality ratings from published academic research ([fög, University of Zurich](https://www.foeg.uzh.ch/), and MQR) with explicit provenance, alongside ownership and paywall information. The product's job is to help readers see beyond political and language bubbles — and to send them straight to the original articles.

## Three rules that shape the code

| Rule | How it is enforced |
| --- | --- |
| **1. Drive readers to articles, never replace them** | Syntheses explain differences in framing rather than retelling the news. Outbound links to the original reporting are the primary action on every story page. |
| **2. Never judge, always attribute** | unbubble never labels an outlet left, right or wrong in its own voice. Published studies carry the citation, and AI outputs describe framing differences without rendering a verdict. |
| **3. Process, do not republish** | Full article text lives in `article_content`, which has no Pydantic schema, no API code path, and is purged on a retention schedule. An AST test fails the build if the API package ever imports it. |

## Tracked Swiss coverage

The launch set covers **16 outlets across 14 newsrooms and 12 owners**, read through 42 verified RSS feeds and sitemaps (`seeds/`). Every feed path was verified directly on the publisher's site (`<link rel="alternate">`, `Sitemap:`, or publisher documentation), and both `robots.txt` (fail-closed) and paywalls are respected without exception.

| Language region | Count | Outlets |
| --- | :---: | --- |
| **Deutschschweiz (`DE`)** | 9 | SRF News, Neue Zürcher Zeitung, Tages-Anzeiger, WOZ Die Wochenzeitung, Die Weltwoche, Watson, Blick, Republik, P.S. Zeitung |
| **Romandie (`FR`)** | 5 | RTS Info, Le Temps, watson Romandie, Blick Romandie, Le Courrier |
| **Svizzera italiana (`IT`)** | 2 | RSI News, Corriere del Ticino |

## How the system works

```mermaid
flowchart LR
  Feeds["RSS & Sitemaps (42)"] --> Crawl["Lawful Crawl (robots.txt + paywall)"]
  Crawl --> Analysis[("article_content (analysis store, purged)")]
  Crawl --> Embed["BGE-M3 Embeddings + Decision Model"]
  Embed --> Cluster["Story Tracking & Gate"]
  Analysis --> Synth["Trilingual Extraction, Framing & Synthesis"]
  Cluster --> Synth
  Synth --> Guard["Mechanical Guardrails + Review Triage"]
  Guard --> Display[("Immutable Releases (display store)")]
  Display --> Api["FastAPI Read API"]
  Api --> Web["Nuxt 4 Frontend (DE / FR / IT)"]
```

The end-to-end typing chain is `SQLAlchemy -> Pydantic -> OpenAPI -> hey-api -> Pinia Colada -> Nuxt UI`. A backend schema change that is not propagated through `make client` breaks the frontend build on purpose.

## Repository layout

| Path | Role |
| --- | --- |
| [`packages/core`](packages/core) | SQLAlchemy models, display-safe Pydantic schemas, LLM gateway, guardrails, seed loader |
| [`services/api`](services/api) | FastAPI read-only API (display-safe responses only) |
| [`services/pipeline`](services/pipeline) | Dagster asset graph: ingest, embed, cluster, gate, synthesise, illustrate, release |
| [`apps/web`](apps/web) | Nuxt 4 trilingual frontend (`DE` / `FR` / `IT`), SSR, Markdown twins, `/llms.txt`, OG cards |
| [`prompts/`](prompts) | Versioned prompt files; every published synthesis records its exact prompt hash |
| [`seeds/`](seeds) | Owners, newsrooms, outlets, verified feeds and cited study ratings as YAML |
| [`deploy/`](deploy) | Caddy (TLS, rate limits, S3 illustration proxy), Dagster, cloud-init, backup & release scripts |
| [`docs/`](docs) | Product, architecture, legal reasoning, sources, runbook, ADRs (`docs/decisions/`), evaluations |
| [`openapi.json`](openapi.json) | Committed OpenAPI contract; CI fails if it drifts from the code |

## Getting started

### Requirements

- [uv](https://docs.astral.sh/uv/) (Python 3.12 is fetched automatically)
- Node 26 ([`.nvmrc`](.nvmrc)) and the pnpm version pinned in [`package.json`](package.json)
- Docker with Compose

### Local development

```bash
make install     # uv sync + pnpm install
make bootstrap   # start Postgres and Qdrant, migrate, load seed data
```

Then, in separate terminals:

```bash
make api         # http://localhost:8000/docs
make web         # http://localhost:3000/de
make dagster     # http://localhost:3001 -> Dagster UI (uses .dagster_home/)
```

Run `make help` to list contributor tasks (`make help-pipeline`, `make help-prod`, and `make help-sonar` cover operator and analysis tasks). See [`CONTRIBUTING.md`](CONTRIBUTING.md) for what runs with zero API keys versus one OpenAI-compatible generation key.

### Verification & contracts

```bash
make check       # lint, typecheck, tests, migration drift, OpenAPI & client checks
make fmt         # format Python and autofix lint across both languages
make client      # regenerate openapi.json and apps/web/app/client/
make migration m="add vote entity"
```

### Running the full production stack locally

```bash
make stack          # everything except Caddy, ports bound on loopback
make stack-logs     # follow the Dagster pipeline
make ingest-status  # feed health, article counts, staleness warnings
```

`make stack` runs the same container images and Compose layout as production, minus Caddy (TLS termination). Dagster schedules start `RUNNING` by default.

### Offline static analysis (SonarQube)

```bash
echo 'vm.max_map_count=524288' | sudo tee /etc/sysctl.d/99-sonarqube.conf
sudo sysctl --system

make sonar-pull   # once; the only step that touches the network
make sonar-up     # start SonarQube, generate credentials, mint a token
make sonar        # run tests with coverage, then scan locally
```

Dashboard: <http://localhost:9001/dashboard?id=unbubble>. Telemetry and marketplace phone-home are disabled in [`deploy/sonarqube/docker-compose.yml`](deploy/sonarqube/docker-compose.yml).

## Documentation

| Document | Topic |
| --- | --- |
| [`docs/product.md`](docs/product.md) | What unbubble is, why Switzerland, and what every page must do |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Pipeline stages, technology choices, data model, synthesis |
| [`docs/legal.md`](docs/legal.md) | Swiss copyright reasoning, the two-store split, publisher `robots.txt` findings |
| [`docs/sources.md`](docs/sources.md) | Outlets, study ratings with provenance, story gating |
| [`docs/deployment.md`](docs/deployment.md) | Production layout, CI/CD release path, secrets, backups |
| [`docs/runbook.md`](docs/runbook.md) | Operating and troubleshooting the live pipeline |
| [`docs/decisions/`](docs/decisions) | Numbered, append-only architectural decision records |
| [`docs/evaluations/`](docs/evaluations) | Dated measurements, audits and benchmarks |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | From clone to green tests, proposing sources, correcting ratings |

## Production status & open items

The pipeline runs unattended in production on one Swiss VPS, serving **[unbubble.ch](https://unbubble.ch)** (`docs/project-status.md`, `docs/roadmap.md`). Two items remain deliberately unfinished:

- **No external error-tracking backend is enabled.** Sentry hooks exist and no-op without a DSN; operational failures surface via Dagster, `make health`, `ops-monitor`, and Telegram alerts.
- **Eight of the sixteen outlets carry no measured `left_right` number**, because fög's positioning study measured no Italian-language titles and covers 23 established titles across 61 votes (2018–2025). Those outlets carry an `unbubble_editorial` side with deliberately no score — an invented figure on the fög scale would be indistinguishable from a measured one in every query that reads it.

## License

This repository is source-available under the **Functional Source License, Version 1.1, ALv2 Future License** (`FSL-1.1-ALv2`), which converts irrevocably to the **Apache License 2.0** two years after each version is made available. See [`LICENSE.md`](LICENSE.md) for the full terms.

Bundled typefaces in [`apps/web/server/assets/fonts/`](apps/web/server/assets/fonts) (Newsreader and Schibsted Grotesk) are licensed separately under the SIL Open Font License 1.1; see [`OFL.txt`](apps/web/server/assets/fonts/OFL.txt).
