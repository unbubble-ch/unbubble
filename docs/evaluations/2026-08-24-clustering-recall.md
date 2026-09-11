# Clustering recall — August 2026

> Moved here on 2026-09-11 from `CLAUDE.md` 4.4, unchanged. The rules these
> numbers justify stay in [`../ARCHITECTURE.md`](../ARCHITECTURE.md) 4.4 next to
> the thresholds they set.
>
> The two audits below carry no explicit date in the original. They sit with the
> 2026-08-24 re-benchmark and the corpus sizes match it, so they are filed under
> that month rather than a day invented for them.

## What it settled

Two questions that look like one. First, why the WOZ — a measured pole, and one
of the two outlets the whole comparison exists to reach — barely clusters: the
answer is volume rather than strangeness, which is why `singleton_window_days`
and not a threshold was the fix. Second, how much the clustering misses: little
in article count, but concentrated in exactly the wrong outlets.

## Why one outlet still barely clusters

**Why one outlet still barely clusters, decomposed.** Auditing all 65 WOZ articles against the corpus: 19 outside the 30-day window, 35 with nothing the reranker calls the same event in either direction, 1 lost to the min-of-directions rule, 3 clustered. Of the articles that *can* be evaluated, 83% are genuinely exotic — Politour, Fotokolumne, Leser:innenbriefe, essays. The comparison outlet, also nominally a weekly, is 72% exotic. So the difference in kind is real but modest; the dominant factor is volume, and the second is the window: **WOZ holds ~15 articles inside the 7-day clustering window against Blick's 1152.** Per article the odds are fine — real matches have a median gap of 1–3 days — but a weekly holds one issue where a daily holds seven days of output.

## How complete are the clusters

**How complete are the clusters, measured.** Reranker scores are cached for every pair ever scored, which makes false negatives auditable after the fact: take every pair the reranker calls the same event at ≥0.50 where one side is in a story and the other is in none. Of 71 such pairs, **only 11 would add a newsroom, across 10 of 212 stories** — the rest are additional articles from a newsroom the story already counts, which move "7 Artikel" but not "3 Redaktionen". Of the 12 newsroom-adding cases, 5 are simply older than the seven-day clustering window. The residue skews towards **RSI, Corriere del Ticino and Weltwoche**, which is the worst place for it: an Italian outlet dropping off a cross-language story is this product's differentiator failing, and Weltwoche is a measured pole. Story snapshots are clean — 0 stories hold fewer members than their cluster.

## What this does not show

Both audits are one corpus at one moment, before the bge-m3 switch recorded in
[`../decisions/0002`](../decisions/0002-embedding-model.md). The recall figure
is a lower bound by construction: it can only find false negatives among pairs
the reranker was ever asked to score, so a pair that retrieval never surfaced is
invisible to it.
