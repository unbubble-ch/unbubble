# Why the ingest job missed every second tick, and what the commentary linker was paying for

Date: 2026-09-15. Measured on production, the day decision 0012 went live.

## The symptom

The ingest job is scheduled at :07 and :37. Its schedule declines a tick while
the previous run is still going, and on 2026-09-15 it declined every second
tick: the run of 14:37 finished at 15:34. Step timings from Dagster's event log
for the last 30 hours before the deploy, all runs alike:

| Step | Minutes per run | Note |
| --- | --- | --- |
| `cluster_stories` | 14–26 | reranker-bound: tracking pairs for every new primary |
| `link_commentary` | 21–26 | reranker-bound, and nothing of it cached |
| everything else together | < 4 | |

Both steps are paced by the hosted reranker at one request per 1.3 s (the
account's 60/min ceiling with a margin), so minutes translate directly into
requests: the linker made roughly 1000 requests per run. The 14:37 run also
lost ten minutes to two `502 Bad Gateway` answers, because the client retried
only `429` and Dagster restarted the step from zero each time.

## Where the linker's requests went

`link_commentary` visits every published event story on every run: 447 that
day, no date filter. For each it retrieves the candidate pool again and asks
the reranker for up to 12 candidates × the story's members, plus a reverse
call for anything near the ceiling, and writes the same three links it wrote
an hour earlier. Two facts made this mostly waste:

1. **The pool of an old story is frozen.** A candidate must be published within
   `commentary_window_days` (7) of the members' dates, so once the newest
   member is older than a week, nothing new can ever enter the pool. 101 of
   the 455 published stories were past that point that afternoon -- a young
   corpus, reset eight days earlier -- and the linker re-scored their pools
   anyway; in a corpus a month old it is most of them.
2. **No score was kept.** The gate caches its verdicts in `pair_score`; the
   linker cached nothing, so the same (candidate, member) question was paid
   for every hour.

The opinion label from decision 0012 was about to make this worse, not
better: with every article labelled, the share of candidates passing the
`is_opinion` filter rises from a few percent to all of them, and the per-story
cap of 12 reranker calls becomes the norm. At 447 stories that is
447 × 12 × 1.3 s ≈ 116 minutes per run, longer than the hour.

## Why the existing cache could not simply be reused

The obvious fix -- route the linker through `pair_score` -- changes the
answers, not only the cost. `pair_score` holds one number per unordered pair,
the lower of both directions once a pair looks like an edge, because that is
the statistic the same-event gate is calibrated on. The linker reads the
*higher* direction on purpose (docs/ARCHITECTURE.md 4.4: an essay as the query
scores 0.807 against a report that scores it 0.13 the other way round), and
its floor and ceiling were tuned on that.

Measured on the 194 commentary links live that afternoon, 170 of which had at
least one cached pair with a member of their story (the tracker had scored
those pairs when the opinion piece arrived):

| | Links |
| --- | --- |
| cached score below the linker's floor (0.05) | 52 |
| cached score at or above the ceiling (0.15) | 26 |
| would survive unchanged | 92 |
| mean forward score (what the linker used) | 0.286 |
| mean cached score | 0.103 |

So 78 of 170 links, 46 %, would have vanished. That is a decision about the
feature, not a cache. The linker therefore gets a cache of its own,
`directed_score`, keyed on (query article, document article), and its rule
stays exactly as it was.

## What changed

- `clustering.commentary._select` scores through `rerank_edges.score_directed`.
  A (candidate, member) pair is asked once; a new member costs one call per
  candidate, a new candidate one call per story.
- Stories whose window has closed are skipped and keep their links
  (`accepts_new_candidates`). The asset reports them as `stories_frozen`. On
  the day of measurement this covered 101 of 455 published event stories,
  because the story table had been reset eight days earlier; the share grows
  as the corpus ages, and the cache carries the rest.
- Each run spends at most `commentary_max_requests_per_run` reranker requests
  (600, about 13 minutes at the hosted pace), newest stories first; the rest
  keep their links and wait for the next run. Without it the first run on an
  empty cache -- 354 open stories times up to 24 requests -- would have taken
  close to three hours and blocked every ingest tick meanwhile.
- The asset no longer retrieves each story's candidate pool twice.
- `unbubble_core.rerank` retries `429`, `5xx` and dropped connections with
  the same escalating wait; `4xx` still fails at once.
- `retention_purge` deletes `pair_score` and `directed_score` rows older than
  the full-text retention. `pair_score` had reached 399 415 rows, 117 MB, in
  eight days with no reader for rows older than the two-week windows.

## Requests, not pairs: the tracker's fragmentation

The hosted account limits requests per minute, and one request scores one
query against many documents. So the cost of a set of pairs is the number of
requests they are folded into, and that is decided by which side of each pair
is read as the query. `score_pairs` grouped by the smaller article id, which
is a coin toss: for a new article proposed against two open stories (eight
anchors each, sixteen pairs) roughly half the anchors sort below the article
and each became a request of its own. About 25 new primaries arrive per
half-hour run; the tracker made about 780 requests, some 30 per article, where
one or two would do.

The direction of the first pass is free by design, because the confirming
pass reads the other side for anything above the threshold. The grouping now
picks, per pair, the endpoint that appears in more pending pairs
(`rerank_edges.group_by_query`): a fan of anchors around a new article is one
request, a fan of new articles around a hot story's anchor is one request.

The chunk of 128 documents per request replaces 32. The old figure guarded
TEI's 2 MB body limit when texts carried full bodies; the reranker text is
title plus teaser now, and the hosted service answered a 256-document request
in 1.4 s when probed on 2026-09-15. Both assets report `reranker_requests` and
`reranker_documents`, so the ratio is read from Dagster rather than inferred
from minutes.

## What to read after the deploy

The same Dagster event-log query, over the first day at the new image:
`cluster_stories` should fall from 14–26 minutes to a few, with
`reranker_documents / reranker_requests` well above one; `link_commentary`
should take under three minutes on a normal run once the cache is warm (the
first runs spend their 600-request budget); the ingest job should fit its
half-hour; and `stories_frozen` should grow towards most of the published
count as the corpus ages. The count of commentary links must not drop: the
rule did not change, only who pays for it.
