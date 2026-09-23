# What the front page measures a story's age from — 23 September 2026

## What it settled

Why the White House press ban, one of the week's most-covered stories, was not
on the front page although it was published and complete. The age rules dated
every story by its first article, so the page retired the stories that were
still growing. [Decision 0017](../decisions/0017-age-from-coverage.md) now
dates a story by its coverage (`active_at`). Clustering was not the cause, and
the embedding and reranker models were left alone.

## Method

Production database and vectors copied locally with `make sync-prod-db
ARGS="--with-vectors"` on 2026-09-23 08:32 UTC.

1. **Where the articles went.** A title/teaser search for the press ban in
   DE/FR/IT over 14 days found ~30 articles. Nearly all were in one published
   story (one follow-up, Melania Trump travelling with CNN, was in none),
   `trump-verbietet-cnn-politico-und-ms-now-zutritt`: 48
   articles, 12 titles, three languages, 26 releases. The API served it at its
   URL but not on `/v1/frontpage`.
2. **When it left.** `routers.home.assemble` was re-run with its clock set to
   earlier times, over the stories published by then. The story led on 09-18
   21:00, sat in «top», the trilingual section or «latest» until 09-21 18:00, and was gone
   from 09-21 21:00 UTC, 72 hours after `first_published_at` (09-18 19:51).
3. **How common it is.** Per published story, the titles with a released
   article in the last 24 and 48 hours, for stories older than 72 hours.
4. **The replay.** The page every three hours from 09-18 09:00 to 09-23 09:00
   (41 snapshots), under the old rule and the shipped one. For each snapshot
   `active_at` is recomputed by the shipped `unbubble_core.frontpage.active_at`
   over only the release articles published by then. Stories carry today's
   release otherwise, so headlines and outlet lists are the current ones.

## Results

The press-ban story by day, released articles:

| day | 09-18 | 09-19 | 09-20 | 09-21 | 09-22 |
|---|---|---|---|---|---|
| articles | 5 | 10 | 1 | 17 | 15 |
| titles | 5 | 7 | 1 | 10 | 8 |

32 of 48 arrived after the story left the page.

At 2026-09-23 ~08:30 UTC, 18 stories older than 72 hours had three or more
titles with an article in the last 24 hours. The largest were the Grönland
agreement (107 h old, 11 titles in the last day, newest article 5 h old), the
Iran war, EU sanctions on Russia and the Xhaka affair.

The replay, means over 41 snapshots (median for the hour columns):

| | dated by first article | dated by `active_at` |
|---|---|---|
| stories on the page | 41.5 | 40.1 |
| of which 3+ newsrooms wrote in the last 24 h | 9.0 | **14.9** |
| of which no article in the last 48 h | 16.6 | **12.9** |
| hours since the newest article (median) | 20.0 | 15.6 |
| hours since first publication (median) | 44.9 | 115.0 |
| overlap with the page 24 h later (Jaccard) | 0.34 | 0.35 |
| distinct stories shown over five days | 156 | 150 |
| snapshots showing the press-ban story | 24 | 36 |
| snapshots it leads | 1 | 13 |
| snapshots showing the Grönland story | 21 | 21 |
| snapshots it leads | 7 | 9 |

Two alternatives were simulated with a scratch version of the rule that
counted titles rather than newsrooms (so the numbers are close to, not equal
to, the table above):

| | newest article | 3rd-newest title |
|---|---|---|
| 3+ titles in the last 24 h | 12.4 | 15.1 |
| no article in the last 48 h | 10.2 | 12.9 |
| overlap 24 h later | 0.37 | 0.35 |

## What it does not show

- One five-day span, one production copy. The week was dominated by several
  multi-day international stories; a quiet week may look different.
- The replay uses today's releases for every snapshot, so a story's headline
  and outlet list are its latest ones even at earlier times, and stories later
  withdrawn or merged are missing.
- Whether readers prefer the result was not measured. "Newsrooms active in the
  last 24 hours" is our proxy for "what Switzerland is reading about".
- About 13 stories per page still have no article in two days. Which of the
  exemptions (blind spots, single voices, debates, the minimum pool) admit them
  was not broken down.
- A wrong attachment now keeps a story on the page longer. The same data has
  one: Xhaka's confession on 09-21 joined the story founded on 09-16 by Patrick
  Fischer's appeal against his ban over a Covid certificate.

## Reproducing it

After `make sync-prod-db ARGS="--with-vectors"`, the core of the replay is
below; run from the repository root with `uv run python`. The counters behind
the table (live and dead stories per page, the Jaccard overlap, where the two
watched stories sit) were a scratch script and are not in the repository. The
"dated by first article" column is the same loop with `active_at` replaced by
`story.first_published_at` in `patched`.

```python
from datetime import UTC, datetime, timedelta
import unbubble_api.routers.home as home
from unbubble_api.queries import published_stories, release_loads, released_sources
from unbubble_core.config import Settings
from unbubble_core.db import session_scope
from unbubble_core.enums import Language
from unbubble_core.frontpage import active_at

settings, orig = Settings(), home.story_summary
with session_scope() as db:
    everything = list(db.scalars(published_stories().options(*release_loads())))
    visible = {}
    for s in everything:
        reporting, commentary = released_sources(s)
        visible[s.id] = [
            (l.article.published_at, l.article.outlet.newsroom_id) for l in reporting + commentary
        ]
    t = datetime(2026, 9, 18, 9, tzinfo=UTC)
    while t <= datetime(2026, 9, 23, 9, tzinfo=UTC):

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return t

        home.datetime = Clock

        def patched(story, *a, _t=t, **kw):
            seen = [(pa, n) for pa, n in visible[story.id] if pa and pa <= _t]
            return orig(story, *a, **kw).model_copy(
                update={
                    "active_at": active_at(
                        story.first_published_at, seen, newsrooms=settings.story_gate_min_newsrooms
                    )
                }
            )

        home.story_summary = patched
        page = home.assemble(
            db,
            Language.DE,
            settings,
            12,
            stories=[s for s in everything if s.first_published_at and s.first_published_at <= t],
        )
        shown = [page.lead] + [x for section in page.sections for x in section.stories]
        ...  # count what the table reports
        t += timedelta(hours=3)
```
