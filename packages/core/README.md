# unbubble-core

The shared package. Both the Dagster pipeline and the read API import it, and
nothing here imports either of them.

Four kinds of thing live here, and knowing which is which is most of what you
need to find your way around.

## Rules

Pure functions over small values. No database session, no HTTP client, no
model. These are the product's actual decisions, which is why they are the part
worth arguing about and the part that is easiest to test.

| Module | Decides |
| --- | --- |
| `ratings.py` | Which side of the scale an outlet sits on, and whether a story is a blind spot on one side. |
| `sources.py` | How a story's articles collapse to the newsrooms that covered it, syndication included. |
| `frontpage/` | What reaches the front page and where it goes: `scoring`, `selection`, `distribution`, `fit`, over the `sections` table. |
| `llm/guardrails/` | Whether a generated synthesis may be published: outlet names, quotes, lean claims, blind spots. |
| `topics.py` | Whether a cluster is sport, which the gate refuses. |
| `headlines.py` | Whether a translated headline is usable. |
| `text.py` | Which of the three languages a piece of text is written in. |
| `analysis.py` | How much source material one article's bias analysis rested on. |

## Contracts

Shapes that cross a boundary, and the reason most of them are strict.

- `schemas/` — what the API may serve. Everything inherits `DisplaySchema`,
  which forbids undeclared fields, so handing a mapper a value it does not
  declare is an error rather than a silent discard.
- `llm/schemas.py` — what a model must return for its output to be parsed.
- `seed/schema.py` — what `seeds/*.yaml` must contain. Also strict, because a
  seed file is edited by hand and a misspelled key used to seed a default.
- `ranking.py` — the protocol the front-page rules read a story through, so
  they are not typed against one endpoint's response model.

There is deliberately no schema for `ArticleContent`. Full article text has no
representation here and therefore no way out through the API, which is a
structural property a test enforces rather than a promise.

## Infrastructure

`db.py`, `vectors.py` (Qdrant), `rerank.py`, `llm/client.py` and its providers,
`spend.py`. Clients and stores. If a rule needs one of these, the rule is in the
wrong place.

## Reference data

`models/` are the SQLAlchemy tables and `migrations/` their Alembic history;
`seed/` loads `seeds/*.yaml` into them. `config.py` is one `Settings` object
read from the environment.

## Working here

```bash
uv run pytest packages/core/tests      # needs Postgres for a handful; the rest skip
uv run mypy packages/core/src
```

`testing.py` ships builders for the display shapes so a test that needs an
outlet does not spell one out. Use them: when a field stopped having a default,
one builder changed instead of thirty-five tests.
