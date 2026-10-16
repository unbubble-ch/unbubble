# A decision model for pair scoring and the closed checks — 16 October 2026

## What it settled

TypeSafe's Jev decision model (`typesafe/jev-1.14`, through OpenRouter) finds
far more of the links between articles about one occurrence than the
cross-encoder and the language-model checks do today: estimated pair recall
rose from 67–70 % to 91–93 % in two replays of the same 78 hours. Its wrong
joins were about as many as production's in one replay and more in the other,
and in both they were mostly follow-ups put into the original story, which is
also production's commonest error. Lowering the cosine gates buys nothing, a
DeepSeek pass does not separate follow-ups better, and Jev alone is worse than
DeepSeek at an article's kind. [Decision 0035](../decisions/0035-decision-model-for-placement.md)
records what was done with this.

## Method

**Corpus.** A production copy synced on 2026-10-15 at 08:17 UTC
(`make sync-prod-db ARGS="--with-vectors"`): 36,673 articles. The replay span
is 2026-10-12 00:00 to 10-15 06:00 UTC, 2,711 primaries arriving in it.

**Labelled sets, no replay.** The 72 threshold pairs of
`tools/embedding-benchmark/threshold_labelled.json`; the 627 within-cluster
pairs of the 100 clusters in `2026-09-30-discovery-merges-labels.csv`; the 112
candidates of `2026-09-30-discovery-merges-attachments.csv`; the 260 articles
of `2026-09-30-article-kind-labels.csv`. The second and third were labelled by
an agent, not a person (see that evaluation).

**Replays.** A clone of the copy was rolled back to the span's start: every
story, member, check and label made after it removed, every article arriving
after it hidden. The real Dagster assets (`classify_opinion`, `classify_kind`,
`cluster_stories`, `story_gate`, `link_commentary`, `discover_debates`,
`thread_stories`) then ran in 39 two-hour steps under a travelled clock, with
articles released at their arrival time and database timestamps restamped to
the simulated clock after each step. Production's own stories over the span
are the baseline. Run A: Jev everywhere, a yes/no same-occurrence question,
edge 0.15, cluster cut 0.85, partition cut 0.85, attachment 0.25. Run B: the
kind taken from Jev only at confidence ≥ 0.8 and from DeepSeek otherwise, a
three-way same-occurrence question (same / later step / unrelated), edge 0.3,
cluster cut 0.7, partition cut 0.6, attachment 0.3. Run C: run B with the
tighter cluster cut of run A (0.85), the 48-hour rule and the sport rule of
[decision 0035](../decisions/0035-decision-model-for-placement.md), on run B's
cached pair scores (the same question). The 48-hour rule was removed after
run C (decision 0035 says why); run C's 13 verdicts changed by it are 1.8 % of
its 728 attachment verdicts, too few to move the figures below.

**Judging.** Per run, 60 random pairs only Jev put in one story and 60 only
production did, shuffled and shown with headline and teaser but not their
side, rated same / followup / different by an agent instructed with the
definition in `prompts/confirm_attachment.md`. One judge rated both runs.

## Results

Labelled sets, Jev against what production uses:

| set | measure | production | Jev |
|---|---|---:|---:|
| 627 hard within-cluster pairs | AUC | 0.82 (cross-encoder) | 0.98 |
| same, at the threshold in use | kept / passed cross-event | 87 % / 57 % (0.15) | 96 % / 13 % (0.15) |
| 100 clusters, average linkage | mixed separated / genuine split | 28 of 32 / 1 of 56 (LLM check A) | 28 of 38 / 1 of 62 (cut 0.9) |
| 112 candidates | member decision agrees | 102 (DeepSeek) | 100 |
| 260 articles | kind agrees | 241 (DeepSeek) | 232; 182 of 187 at confidence ≥ 0.8 |

Replays (pairs are co-membership pairs of articles arriving in the span):

| | production | run A | run B | run C |
|---|---:|---:|---:|---:|
| stories founded | 188 | 220 | 179 | 183 |
| pairs in one story | 2,236 | 2,933 | 2,937 | 2,966 |
| pairs only this side joined | — | 1,133 (vs 436) | 1,089 (vs 388) | 1,125 (vs 395) |
| Jev-only pairs judged same | — | 54 / 60 | 48 / 60 | 51 / 60 |
| production-only pairs judged same | — | 38 / 60 | 34 / 60 | 35 / 60 |
| estimated pair recall | 67–70 % | 91 % | 93 % | 92 % |
| estimated wrong joins among disagreements | 160–168 | 113 | 218 | 169 |
| of which unrelated, not follow-ups | 0–7 | 19 | 54 | 56 |
| kind agrees with production | — | 2,375 / 2,711 | 2,448 / 2,711 | 2,433 / 2,711 |
| Jev spend for the span | — | $0.74 pairs, $0.31 checks | $1.76 pairs (cold), $0.34 checks | $0.06 pairs (cached), $0.33 checks |

Run C's "unrelated" figure rests on three judged pairs, two of them the same
article (a review of the new Smart, which was shown at the Paris motor show)
against two motor-show reports.

Production's fragmentation the replays undid: Pope Leo XIV's lung operation
(three stories), the Hardplatz riot (two), the attacks on Saudi airports (two),
two Vaud residents with cannabis in Thailand (two), the Trump–Putin diesel deal
(two). A probe of 300 random reports found no same-occurrence pair among 529
neighbours below cosine 0.50.

Follow-ups, on 240 judged pairs with the earlier article as founder: Jev called
185 same_event, of them 37 follow-ups; DeepSeek's check B called 187, of them
42. A separate yes/no "new step" question removed 15 follow-ups for 11 true
same-event pairs; routing Jev's low-confidence answers to DeepSeek removed none.
A limit of 48 hours from the newest founder removed 7 follow-ups for 1 true
pair (36 hours: 19 for 5). Production's check B kept 43 of 1,632 `same_event`
verdicts in 30 days past that limit, most of them late coverage of the same
occurrence from another language region.

## What it does not show

The judges were language models, and two of them disagreed sharply on
follow-ups (10 against 26 of the same 60 production pairs). Each judged sample
is 60 pairs, about ±8 points. Pair counts weigh large stories quadratically.
One 78-hour window, stepped every two hours where production runs hourly, and
the replay re-tracked articles from before its start that production had left
unplaced. A story that grew past the sport filter (a protest at a women's
national match founding a story that then took in the match reports) shows the
replay can surface interactions no labelled set covers; others may exist.

## Reproducing it

The 240 judged pairs of both replays, with their side and verdict, are in
[`2026-10-16-jev-decisions-judged-pairs.csv`](2026-10-16-jev-decisions-judged-pairs.csv)
(174 same, 61 followup, 5 different). They are the regression set for any
change to how follow-ups are told apart, for either backend.

Branch `jev-decisions`. The replay harness, comparison and judging inputs are
not in the repository (they read a production copy); they were run from
`backups/jev-replay/` with `replay.py prepare --t0 …`, `replay.py run --until …
--step-hours 2` and `compare.py`, settings
`UNBUBBLE_RERANKER_API_FORMAT=jev UNBUBBLE_DECISIONS_BACKEND=jev` plus the
thresholds above.
