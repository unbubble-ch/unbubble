# Contributing

Thank you for looking. unbubble is a media-criticism product, so the same rule
applies to the code as to the output: every claim carries its source, and
nothing is asserted that cannot be checked. Read the eight binding constraints
in [`CLAUDE.md`](CLAUDE.md) before changing behaviour; they are not style
preferences, and a change that violates one is wrong even when the tests pass.

## From clone to green tests

You need [uv](https://docs.astral.sh/uv/) (it fetches Python 3.12 itself),
Node 26 (the major in `.nvmrc`), the pnpm version pinned in `package.json`'s
`packageManager` field, and Docker with Compose. Node 25 and later no longer
bundle corepack, so install pnpm with npm, which is also how the web image
gets it:

```bash
npm install --global "pnpm@$(node -p 'require("./package.json").packageManager.split("@")[1].split("+")[0]')"
```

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
| `make sync-prod-db` | copy production's database (and with `ARGS="--with-vectors"` its vectors) into the local stack |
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

Most of it, and more than the deployment suggests. Production reaches three
vendors, but only one of them is unavoidable locally.

**Embeddings and reranking run on your machine.** `make stack` starts them as
containers under the `local-inference` profile: BGE-M3 for embeddings and
`bge-reranker-v2-m3` for reranking, the same models production uses hosted.
They need no account and no key. The cost is disk and patience: each downloads
a few gigabytes on first run and wants roughly 6 GB of memory, and on CPU they
are slow but workable. With them up, `embed`, `syndication_detect` and
`cluster_stories` all run against real ingested articles.

**Generation is the one that needs a key.** It is an OpenAI-compatible
endpoint, so any such provider works; production uses DeepSeek V4 Flash through
Scaleway. Without it `extract_article`, `synthesize`, `translate_headlines` and
the slug generator fail loudly rather than degrading, which is the design: a
story with no synthesis stays unpublished rather than appearing half-finished.

Expect a few US dollars a day at production volume, at roughly one cent per
story across all three languages. `UNBUBBLE_LLM_DAILY_SPEND_CAP_USD` defaults
to 25 and the LLM assets skip their batch once it is reached, so a loop or a
prompt edit that re-queues the corpus cannot run up a bill unattended.

**With no keys at all**, this still works: the schema and its migrations, the
seed loader, the API and its display-safe guards, the frontend against seeded
data, the front-page selection and balance rules, the synthesis guardrails
(which are mechanical, not model-judged), the local SonarQube, and `make check`
in full. Most of the domain logic worth contributing to lives in
`packages/core` and needs none of the above.

There is deliberately no committed sample corpus. Shipping one would mean
either fabricating Swiss news coverage, which has no place in a repository
about media credibility, or committing real publishers' headlines and teasers,
which is a different act from serving them beside a link to the original.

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
