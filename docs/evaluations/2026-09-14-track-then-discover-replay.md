# Track-then-discover replay — 14 September 2026

## What it settled

Whether assigning an article to one story *before* clustering
([decision 0011](../decisions/0011-track-then-discover.md)) stops one event
from becoming several stories, and whether the two new numbers — the
attachment threshold and the open period — can keep their initial values. The
baseline is production itself: its story table is the rebuild-then-reconcile
result over the same articles.

## The production baseline, measured on the live database

One week after the story table was rebuilt on 2026-09-07. All counts from
`story`, `story_article` and `story_merge` on 2026-09-14 08:00 UTC.

| Measure | Value |
| --- | --- |
| Published stories | 412 |
| Published stories holding more than `cluster_max_size` (15) members | 53, largest 57 |
| Memberships sitting in more than one published story | 368 of 2974 |
| Published story pairs sharing at least one article | 200 |
| Pairs sharing at least half of the smaller story | 44 |
| Distinct merge proposals between two live stories | 64 (of 5130 rows, none ever read) |
| Published stories about the Sachsen-Anhalt election | 35, four under an identical headline |
| Published stories about the Unterengadin bus crash | 2, sharing 8 of their 27 and 16 articles |
| Single-article stories, all created 2026-09-07/08 | 21 |
| Rows where `article_count` disagrees with membership | 185 of 412 |

The mechanism is deterministic and was read off the two Reisecar stories: the
second was born at 20:29 on 10 September from a five-article French fragment
of which two were already in the first story — 40 %, below the 50 % match
ratio — after the 27-article event could not fit one cluster of at most 15.
Later runs matched both stories above 50 % and fed both.

## Method

`experiments/replay_tracking.py` against a database copied with
`make sync-prod-db ARGS="--with-vectors"` (production as of 08:06 UTC): every
syndication primary published in the last seven days plus the seven days
before them for the rolling window, vectors from the copied Qdrant collection,
reranker scores from the copied `pair_score` cache with misses sent to the
Infomaniak endpoint production uses. Warm start: the 63 trackable production
stories that existed at the start of the span are loaded with their real
anchors and members. Articles are replayed by `published_at` in three-hour
steps through the pipeline's own pure functions: `tracking.assign`,
`grouping.group`, `gate.decide`, `score_pairs`. Parameters varied one at a
time around the committed defaults: attachment threshold 0.10 to 0.30
averaged over the three closest anchors, open period 3 or 5 days, maximum age
none or 7 days; anchor size 8, `cluster_max_size` 15 and `rerank_threshold`
0.15 held fixed.

Known differences from the asset, stated so the numbers are read for what
they are: arrival by publication time rather than fetch time, stories minted
inside the replay anchor on their founding cluster rather than on a first
release, and no single-article stories.

## Results

Seven runs over the same week (7 September 10:00 to 14 September 10:00 UTC,
5316 to 5369 primaries in the span depending on the hour of the run). Production
over the same articles: **346 published stories in 256 events**, where an
event is a connected component of published stories linked by a shared
article. "Mixed" counts replay stories whose members production put in two or
more events; "still split" counts production events whose articles the replay
put in two or more stories. Both lean on production's own, imperfect reading of
what an event is, which is why the two known events were also read by hand.

| Threshold | Open | Max age | Replay stories | Largest | Election event (31 prod stories) | Bus crash (6 prod stories) | Mixed | Still split |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0.10 | 3 d | — | 407 | 70 | 14 | 4 | 50 | 50 |
| 0.15 | 3 d | — | 426 | 66 | 14 | 3 | 28 | 36 |
| 0.15 | 5 d | — | 426 | 66 | 15 | 5 | 33 | 42 |
| 0.15 | 3 d | 7 d | 446 | 64 | 14 | 3 | 32 | 42 |
| **0.20** | **3 d** | **7 d** | 475 | 63 | 18 | 4 | 24 | 39 |
| 0.25 | 3 d | 7 d | 487 | 61 | 20 | 4 | 20 | 39 |
| 0.30 | 3 d | — | 487 | 60 | 19 | 5 | 12 | 37 |

In every run no article sits in two stories, by construction. The old design
had 368 such memberships.

**The bus crash, by hand.** At 0.20 the event is one story of 52 articles from
the first Blick alert at 16:13 on 10 September to 13 September, plus an
Italian-language follow-up story of 8 (the Dutch royal couple, Cassis in
Soglio), a two-article data analysis, and the SRF chronology of past bus
accidents, which production had already published alone. Production showed
two near-identical stories of 27 and 16 sharing eight articles.

**The election, by hand.** Production's 31-story component is contaminated:
it chains into Ukraine war coverage through shared articles, so five of the
replay's "election" stories are war stories the replay correctly keeps apart.
Of the rest, four are production's own pre-existing duplicates inherited at the
warm start and kept separate by their different anchors -- tracking cannot
merge what already exists twice; that is `ops merge`. The genuinely new splits
are follow-ups: the BSW as kingmaker, the Bundestag debate, the Merkel
reaction, the polls a week later. At 0.15 the election stories also attracted
pieces that are about the AfD but not the election ("Hände weg von dieser
EU!", the Siegmund press-conference row), which is what the higher threshold
removes; one such piece still attaches at 0.20 and none at 0.30.

**Rolling coverage.** One inherited Ukraine story grew to 40 articles across
the whole week: a new strike every day, each scored as the same event as the
founding reports, so the quiet-period rule never closed it. `story_max_age_days`
(7) was added after that run and bounds a story's life to the clustering
window; inside this one-week span it bites exactly at the end.

**What did not help.** An open period of five days changed nothing for the
better (426 stories, the bus crash 5 instead of 4). A threshold of 0.10
attached 100 more articles and mixed 50 stories instead of 28.

**Cost.** With the pair cache warm a seven-day replay takes about 10 minutes on
one RTX 4090 over the tailnet; the cold first pass scored 455k fresh pairs in
46 minutes. Against the hosted reranker at 60 requests a minute the same run
did not finish its first step in 40 minutes.

## What it does not show

One span of one week, on the corpus that motivated the change, so the numbers
say how the rules behave on this week's news and not on a quiet one. The
"production events" the replay is compared against are components of
production stories joined by shared articles — production's own, imperfect,
reading of what an event is — so a replay story that mixes two of them may be
right and production wrong; the two known events were checked by hand for
that reason. Nothing here measures the singleton guards or the merge
operation, which are covered by unit tests.

## Reproducing it

    make sync-prod-db ARGS="--with-vectors"
    uv run python -m unbubble_pipeline.experiments.replay_tracking --days 7 --step-hours 3 \
        --threshold 0.20 --dump-event Engadin --dump-event Sachsen-Anhalt

Branch `story-tracking`, the commit that carries this file. Cache misses need the
reranker `UNBUBBLE_RERANKER_API_BASE` names; without one the run fails
loudly rather than scoring nothing.
