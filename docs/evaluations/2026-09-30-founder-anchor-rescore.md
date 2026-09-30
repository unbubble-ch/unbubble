# Founder-anchor rescore — 30 September 2026

## What it settled

Before merging the founder anchors of decision 0021, we asked what the rule
refuses and whether the refusals are drift or genuine follow-ups. Before a
story's first release the refusals are almost all drift, 13 of a sampled 14.
After it, about 4 in 14 of a much smaller set are genuine follow-ups. Those
become stories of their own and are not lost, so they can be merged back. The
rule was merged on that basis. This is a rescore from cached scores, not the
full replay the audit asked for. What that leaves unmeasured is under *What it
does not show*.

## Method

- **Corpus:** a copy of production synced on 2026-09-30 at about 09:00: 24,106
  articles and 1,067,603 cached `pair_score` rows (`BAAI/bge-reranker-v2-m3`).
- **Population:** every published event story created since 2026-09-15, the
  same population as the [coherence audit](2026-09-29-story-coherence-audit.md).
- **Attachments:** every member that is not a founder. Founders are the
  members sharing the story's earliest `story_article.added_at`.
- **Before the first release:** each attachment is scored against the
  founders, at most 8, earliest published first.
- **After the first release:** each attachment is scored against version 1's
  non-commentary sources, founders first, at most 8. That is `anchor_ids` on
  this branch.
- **Score:** the mean of the three best cached scores, taking the lower reading
  when a pair is cached in both orders, against the 0.20 attachment bar.
- **Held fixed:** no reranker call was made, so only cached pairs count. The
  24-hour lead bound was not applied.
- **Reading:** one reader, not blind, judged two random samples of 14 refusals
  (seed 7) from the headline of the attachment and of two founders.

## Results

| Attachments | Kept | Refused | Not scored against the anchors |
|---|---:|---:|---:|
| Before the first release | 429 | 261 | 143 |
| After the first release | 2078 | 89 | 162 |

Of the 350 refusals, 53 are in a language none of the story's founders
writes in: 26 before the first release, 27 after.

**Sampled refusals, judged by reading:**

- **Before the first release:** 13 of 14 were drift. Examples are a Le Courrier
  budget piece in the PLR Vaud candidacy, cycling and doping news in the Berlin
  Marathon, a Susan Sarandon arrest in the Hamas warning story, travel tips in
  the autumn-recipes story, and cantonal ballot items in the neutrality vote.
  One was a genuine follow-up: Le Temps's interview with the bishop hosting the
  Pope, in the papal visit.
- **After the first release:** about 10 of 14 were drift. Most were sport:
  U21, transfers, Georgia's coach and the anthem row in the Nations League
  story, and hockey in the Xhaka doctor story. About 4 were genuine follow-ups:
  two reactions in the Xhaka vaccination story, and two reactions to the
  neutrality vote in the combined vote-result story. That story was founded on
  the food-initiative reports, which the neutrality pieces do not match.

**Named stories, refused out of all members:**

| Story | Refused | Members |
|---|---:|---:|
| Berlin Marathon | 28 | 55 |
| Nordmazedonien | 37 | 90 |
| Okafor | 25 | 52 |
| Xhaka investigation | 22 | 82 |
| Stadelhofen | 12 | 37 |
| Hayden Panettiere | 10 | 24 |
| Ständerat VAT | 5 | 29 |
| Lucens | 9 | 71 |

Lucens reads low because most of its drift was never scored against its
founders, not because it was kept.

## What it does not show

- **The 305 attachments never scored against the anchors.** A live run would
  score them. The audit found that such attachments mostly fail, but this
  rescore does not measure it.
- **What happens to a refused article next.** It goes to discovery and may
  found or join another story. Only a replay shows the resulting story counts
  and splits.
- **The 24-hour lead bound**, which refuses further articles on top of these.
- **Two samples of 14, read by one reader who knew the hypothesis.** The ratios
  are indicative, not rates.
- **Cross-language follow-ups.** Genuine ones exist, for example the Corriere
  del Ticino on the F-35 fixed price. The samples drawn were mostly French
  sport drift, which says nothing about how often a real Italian or French
  follow-up is lost.

## Reproducing it

`make sync-prod-db`, then a script that follows the method above with SQL over
`story`, `story_article`, `story_release` (version 1), `story_release_source`
and `pair_score`. The script was not kept. The full replay that would supersede
this entry is `python -m unbubble_pipeline.experiments.replay_tracking --days 10`
from this branch and from its parent, and it needs several hours on the local
reranker.
