# unbubble.ch — agent guide

unbubble.ch is a Swiss news perspective platform. It ingests articles from a
hand-selected set of high-quality Swiss outlets across the German, French and
Italian language regions, clusters articles about the same event into stories,
and for each story generates a trilingual, AI-written comparison of how
different newsrooms frame the topic. Every outlet carries a political-lean
label from published academic research (fög, University of Zurich) with its
citation, plus ownership, quality and paywall information. The product's job is
to give Swiss readers perspective across political and language bubbles and to
send them to well-written original articles.

This file is the index. It carries the rules that change what you are allowed
to write; everything else is delegated to the documents in the table below.

## The rules that are not negotiable

These are binding design constraints, not preferences. Code that violates one
is wrong even if it passes the tests.

1. **Drive readers to articles, never replace them.** The synthesis explains
   how coverage differs. It is never a retelling of the news that makes reading
   the original unnecessary. Outbound links are the primary call to action.
2. **Never judge, always attribute.** unbubble never says in its own voice that
   an outlet is left, right, or wrong. The study says it, with a citation. Where
   no study measured a title, the row says so and carries no invented number: a
   fabricated score on the fög scale is indistinguishable from a measured one in
   every query that reads it.
3. **Process, do not republish.** Full article text lives in `article_content`,
   which has no Pydantic schema and no API code path, and is purged on a
   retention schedule. A test fails the build if anyone breaks that. Quotes in
   syntheses are capped at 25 words, always attributed, at most one per
   newsroom.
4. **Lawful access is a hard requirement.** Never circumvent a paywall or a
   registration wall. robots.txt handling is fail-closed: if it cannot be read,
   we do not fetch. `UnbubbleBot` is a genuinely distinct, honestly identified
   user agent and must never masquerade as a browser or as another crawler.
5. **Trilingual by construction.** UI, syntheses and methodology exist in DE,
   FR and IT for every story. Do not generate one language and translate it.
6. **Failures are loud.** A misconfiguration fails at startup; an asset that
   attempted work and achieved none is red. `BLE001` is a lint error, so a blind
   `except Exception` needs a `# noqa: BLE001  # <why, and where it is visible>`
   comment, and that comment *is* the approval.
7. **A published story is stable.** Re-clustering may propose merges, never
   silently change a published story, its slug or its URL. The API reads only
   immutable releases, and a story stays private until it has a complete
   three-language one.
8. **Nothing is shown before it is finished.** No "summary to follow" page, no
   card in a language whose headline does not exist yet.

## Conventions

- Comments and commit messages explain **why**, phrased so they still read
  correctly once the change that produced them is old news. Never "changed X to
  Y". See [`CONTRIBUTING.md`](CONTRIBUTING.md).
- State what was measured, with the corpus size. A threshold with no number
  behind it is a guess wearing a decimal point.
- `seeds/` is the authority on outlets, feeds, owners and ratings. A rating
  dropped from the seeds is deleted, not retired: a stale one on a second scale
  makes "the quality rating" whichever row the query returns first.
- One rule lives in one place. `unbubble_core.sources.group_sources()`,
  `unbubble_core.ratings.is_blind_spot` and the served lean thresholds exist
  because the same rule was independently derived in two or three places and
  they disagreed in ways a reader could see.
- Decisions that were genuinely open go in `docs/decisions/` as numbered,
  append-only records. Measurements go in `docs/evaluations/`. Neither is edited
  in place; a reversal is a new file that says why.

## Where everything is

| Document | What it answers |
| --- | --- |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | How the system works: pipeline, technology choices, data model, synthesis. Start here. |
| [`docs/product.md`](docs/product.md) | What unbubble is, why Switzerland, what the front page and story page must do. |
| [`docs/legal.md`](docs/legal.md) | Swiss copyright reasoning, the two-store architecture, what the publishers' robots.txt files actually say. |
| [`docs/sources.md`](docs/sources.md) | The outlets, their ratings and provenance, the story gate. |
| [`docs/project-status.md`](docs/project-status.md) | Phase status, open items, definition of done. |
| [`docs/roadmap.md`](docs/roadmap.md) | What is left, in what order, what "done" means per phase, and the measured running costs. |
| [`docs/analytics.md`](docs/analytics.md) | What the site counts about readers, anonymously, and which Umami reports answer which question. |
| [`docs/private-alpha.md`](docs/private-alpha.md) | The private-alpha release policy and how an operator withdraws a story. |
| [`docs/runbook.md`](docs/runbook.md) | Operating the live pipeline, indexed by the task you have. |
| [`docs/deployment.md`](docs/deployment.md) | Production layout, release path, secrets, backups. |
| [`docs/decisions/`](docs/decisions/) | Numbered decision records. |
| [`docs/evaluations/`](docs/evaluations/) | Dated measurements, audits and benchmarks. |
| [`promo/welcome-film/README.md`](promo/welcome-film/README.md) | The welcome film for first-time visitors: how it is built and rendered in three languages. |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | Clone to green tests, and what `make check` runs. |
| [`README.md`](README.md) | The short public introduction. |

### Section numbers in source comments

Roughly 170 comments in the Python, TypeScript and YAML source cite this
document by section number, from when it was a single 869-line handover file.
Those numbers are preserved in the split, so a citation resolves like this:

| Citation | Now in |
| --- | --- |
| `CLAUDE.md 1.x`, `CLAUDE.md 8.x` | `docs/product.md`, same number |
| `CLAUDE.md 2.x` | `docs/legal.md`, same number |
| `CLAUDE.md 3.x` | `docs/sources.md`, same number |
| `CLAUDE.md 4.x` … `CLAUDE.md 7.x` | `docs/ARCHITECTURE.md`, same number |
| `CLAUDE.md 9`, `10.x`, `11`, `Phase N` | `docs/project-status.md`, same number |

Do not renumber a section. If something genuinely new needs a home, add a
lettered one; `8.2b` is the precedent.

## Working here

`make check` is what CI runs: lint, typecheck, tests, migration drift, the
frontend build, and the OpenAPI and generated-client checks. Run it before
proposing a change. `make help` lists every target.

Three services and one shared package: `packages/core` holds the SQLAlchemy
models, the display-safe Pydantic schemas and the domain rules; `services/api`
serves them; `services/pipeline` is the Dagster asset graph; `apps/web` is the
Nuxt frontend, which consumes a client generated from the committed
`openapi.json`. A backend schema change that is not propagated breaks the
frontend build on purpose.
