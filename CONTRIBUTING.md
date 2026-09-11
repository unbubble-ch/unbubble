# Contributing

Thank you for looking. unbubble is a media-criticism product, so the same rule
applies to the code as to the output: every claim carries its source, and
nothing is asserted that cannot be checked. Read the eight binding constraints
in [`CLAUDE.md`](CLAUDE.md) before changing behaviour; they are not style
preferences, and a change that violates one is wrong even when the tests pass.

## From clone to green tests

You need [uv](https://docs.astral.sh/uv/) (it fetches Python 3.12 itself),
Node 22 with pnpm 10, and Docker with Compose.

```bash
make install     # uv sync + pnpm install
make up          # Postgres and Qdrant only
make migrate seed
make check       # what CI runs
```

`make bootstrap` is those three in one target, and `make help` lists all 61;
the sixteen below are the ones a contributor uses. `make test` works with
nothing running, because tests that need a database take a `session` fixture
that skips when Postgres is unreachable. CI runs Postgres, so they do execute
before anything merges.

## What `make check` runs

`lint` (ruff, eslint), `types` (mypy strict on all three Python packages, vue-tsc
on the frontend), `test` (pytest over `packages/` and `services/`),
`migration-check` (fails if the SQLAlchemy models and the Alembic migrations
have drifted apart), `web-build`, `openapi-check` and `client-check`. The last
two are the end of the typing chain: `SQLAlchemy -> Pydantic -> OpenAPI ->
hey-api -> Pinia Colada -> Nuxt UI`. After changing an API schema run
`make client` and commit both `openapi.json` and `apps/web/app/client/`, or CI
will tell you to.

## The targets that matter

| Target | What for |
| --- | --- |
| `make install` / `make bootstrap` | first run |
| `make up` / `make down` | local Postgres and Qdrant |
| `make api` / `make web` / `make dagster` | the three dev servers |
| `make check` | everything CI runs |
| `make fmt` | format and autofix, both languages |
| `make lint` / `make types` / `make test` | one gate at a time |
| `make migration m="add vote entity"` | autogenerate a migration |
| `make migration-check` | models and migrations agree |
| `make client` | regenerate the spec and the typed frontend client |
| `make seed` | reload `seeds/` after editing an outlet or a rating |
| `make stack` | the whole production stack locally, minus Caddy |
| `make ingest-status` | feed health, article counts, depth per source |
| `make stories` | eyeball the clusters (`--cross`, `--rejected`) |
| `make frontpage` | can the front page fill its sections? |
| `make health` | inference, spend, backlog, queue |
| `make sonar` | local offline SonarQube, see the README |

## What you can do without API keys

The pipeline reaches three vendors and nothing fakes them: generation (an
OpenAI-compatible endpoint), embeddings (OVHcloud BGE-M3 via `/api/text2vec`)
and reranking (an Infomaniak Cohere-compatible endpoint), all documented in
`.env.example`. Without keys you cannot embed, cluster or synthesise, and the
LLM assets fail loudly rather than degrading, which is the design.

Everything else works without a network: schema and migrations, the seed loader,
the API and its display-safe schema guards, the frontend against seeded data,
the front-page selection and balance rules, the synthesis guardrails (which are
mechanical, not model-judged), and `make check` in full. Most of the domain
logic worth contributing to lives in `packages/core`.

## Commit messages

The subject line is a **statement of what is now true**, not an imperative
summary of the diff: *"Make a served schema refuse what it does not declare"*,
*"Stop typing a ranking rule against an HTTP response"*. The body is prose, and
it explains **why** the change was needed, what was measured, and what the old
behaviour cost. It is not a list of files touched; the diff already says that.

The same rule governs code comments. Write them so they still read correctly
when the change that produced them is old news: explain the constraint, not the
edit. "Changed X to Y" is never a comment.

## Proposing a new source

Open a **Source request** issue rather than a pull request against
`seeds/outlets.yaml`, because adding an outlet is an editorial decision before
it is a technical one. What decides it:

- **Subject reach, before politics.** A left-leaning regional weekly was added
  and clustered 0 of 10 articles, because balance is counted on stories and a
  story needs overlap. Ask what national subjects the outlet covers that others
  also cover.
- **A feed that exists, found on the site.** Never a guessed path. Of eleven
  guessed feed URLs, four 404'd and two returned 200 with nothing in them; every
  working replacement came from `<link rel="alternate">`, a `Sitemap:` line, or
  publisher documentation.
- **robots.txt and the paywall.** We do not circumvent either, ever, and
  robots.txt handling is fail-closed.
- **Whether a study rates it.** If no study measured it, it can still be added,
  but it carries a side with no number and says so. An invented figure on the
  fög scale is indistinguishable from a measured one.

## Correcting a rating

Open a **Rating correction** issue with the outlet, the dimension, the value
you believe is right, and the published table or page it comes from. Ratings
are reference data and the citation is the point: each row records the study,
the exact `measured_title` that was scored, the year, the scale and a URL.
The two quality studies are never blended, because different methodologies on
different scales produce a number nobody published and no citation can carry.

## Bugs, security and licence

Use the **Bug report** template, unless it looks like a security problem, in
which case follow [`SECURITY.md`](SECURITY.md) rather than opening an issue.
The project is licensed as described in [`LICENSE.md`](LICENSE.md), and a
contribution is offered on the same terms.
