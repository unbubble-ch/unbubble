# 0002 — Cross-language embedding model

Date: 2026-08-18
Status: **accepted** — `sentence-transformers/paraphrase-multilingual-mpnet-base-v2`

Supersedes the open version of this record. The benchmark CLAUDE.md 4.3
required has been run; this file records the numbers and the decision.

## Context

Cross-language clustering is the riskiest technical component of the product. A
German and a French article about the same event have to land close together in
vector space, or the central feature — showing a Lausanne reader how Zurich
framed the same story — does not work at all.

## The benchmark

`tools/embedding-benchmark/` — a deliberately non-workspace uv project, so
torch never enters the production lockfile.

36 real ingested articles hand-grouped into 10 events across DE/FR/IT, giving
**42 cross-language positive pairs**, plus 9 hard negatives. Grouping came from
named-entity overlap and human reading, never from embeddings, so the benchmark
is not circular.

Two things about the method are worth keeping:

* **The hard negatives carry the experiment.** Several are different Trump
  stories and two are different Meta stories. Without them a model that maps
  all political coverage into one blob scores perfectly and is useless.
* **Retrieval must run against a realistic haystack.** The first run scored
  every model at recall@1 = 1.00 against 45 documents, which measures nothing.
  Re-run against the full 1338-article corpus, the numbers separated.

## Results

| model | r@1 | r@5 | r@30 | separation | usable band | best F1 | threshold | dim | max tokens |
|---|---|---|---|---|---|---|---|---|---|
| **paraphrase-multilingual-mpnet-base-v2** | 0.86 | 0.97 | **1.00** | **0.508** | **+0.046** | **0.96** | 0.510 | 768 | 128 |
| BAAI/bge-m3 | 0.86 | 1.00 | **1.00** | 0.344 | −0.002 | 0.93 | 0.560 | 1024 | 8192 |
| intfloat/multilingual-e5-large | 0.94 | 1.00 | **1.00** | 0.111 | +0.014 | 0.95 | 0.845 | 1024 | 512 |
| intfloat/multilingual-e5-base | 0.89 | 1.00 | **1.00** | 0.104 | +0.006 | 0.93 | 0.845 | 768 | 512 |

*separation* = mean positive similarity − mean negative similarity.
*usable band* = 5th percentile of positives − 99th percentile of negatives, i.e.
the gap between the weakest true pair and the strongest false one. That is the
room a threshold actually has to live in.

## Decision

**`sentence-transformers/paraphrase-multilingual-mpnet-base-v2`**, threshold
**0.52**, 768 dimensions.

Reasoning:

1. **Every model retrieves perfectly at k=30**, which is what the pipeline
   fetches from Qdrant. Recall is therefore not a differentiator, and choosing
   on recall@1 — where e5-large leads — would optimise a number the
   architecture never consults.
2. **Separation is the differentiator, and it is not close.** mpnet's usable
   band is +0.046; bge-m3's is *negative*, meaning no threshold cleanly
   separates true from false pairs. The e5 models are worse still: they push
   everything into 0.77–0.88, so a 0.02 threshold error flips the behaviour of
   the whole system. High absolute similarity is not the same as
   discrimination.
3. **The 128-token limit does not bind.** Measured over the real corpus,
   title + teaser has a median of 49 tokens and a maximum of 97. Zero articles
   exceed 128.
4. It is also the smallest and fastest of the four.

Threshold 0.52 rather than the F1-optimal 0.510: the 99th percentile of
negatives is 0.470 and the 5th percentile of positives is 0.516, so 0.52 sits
just above the worst false pair. This leans towards precision on purpose — a
story that merges two unrelated events is a credibility failure, while a missed
cluster is invisible. The story gate needs three newsrooms anyway.

## The entity boost does not work, and is disabled

CLAUDE.md 4.4 assumes a lexical boost from shared named entities improves
cross-language clustering. Measured, it does not:

| model | boost | separation | usable band | F1 |
|---|---|---|---|---|
| mpnet | 0.00 | 0.508 | +0.049 | 0.96 |
| mpnet | 0.10 | 0.517 | +0.048 | 0.95 |
| mpnet | 0.20 | 0.527 | +0.044 | 0.95 |
| bge-m3 | 0.00 | 0.344 | +0.003 | 0.93 |
| bge-m3 | 0.20 | 0.364 | −0.002 | 0.91 |

The boost raises mean separation slightly while **narrowing the usable band and
lowering F1 in every case**. The reason is obvious in hindsight: hard negatives
share entities *by construction* — that is what makes them hard. Two different
Trump stories both contain "Trump". The boost lifts false pairs as much as true
ones.

The mechanism is kept (`cluster_entity_boost`, `perspekt_pipeline.clustering.
entities`) but defaults to **0.0**. It is cheap to re-enable if a future
benchmark on a larger labelled set says otherwise. spaCy remains useful for
Phase 3 extraction regardless.

Caveat worth stating: 42 positive pairs is a small sample, all from a single
news day. Re-run this benchmark on a week of data before treating the numbers
as settled, and especially before raising the threshold.

## Deployment

This model is not offered by hosted inference APIs, so it is self-hosted via
Hugging Face text-embeddings-inference in the Compose stack. CLAUDE.md 4.2 says
not to self-host *generation*, and that stands — Apertus still runs on
Infomaniak. But 4.3 explicitly contemplates self-hosting embeddings, and it
happens to strengthen the sovereignty argument: article text never leaves the
box to be embedded.

At 278M parameters the model runs acceptably on CPU at MVP volume, so the VPS
needs no GPU. Everything goes through litellm, so switching to an Infomaniak
offering later is a config change plus one re-embedding backfill.

**Infomaniak's own embedding offering was not benchmarked**: it requires an API
key we do not have. If one becomes available, run this benchmark against it
before switching — particularly checking separation, not just recall.

---

## Addendum, same day: what the model choice did *not* solve

Running the chosen model over a real day (1077 articles) exposed two things the
42-pair benchmark could not.

### 1. Single-linkage chaining, and why clustering is now three stages

Union-find over a thresholded kNN graph is single-linkage clustering, and it
chains. Measured:

| threshold | clusters | largest | ground-truth events kept |
|---|---|---|---|
| 0.52 | 27 | **855** | 9 / 9 |
| 0.65 | 91 | 270 | 7 / 9 |
| 0.80 | 63 | 51 | 0 / 9 |

There is no threshold that both keeps events together and avoids a blob
swallowing most of the corpus. Requiring mutual top-k membership barely helped.
So grouping became: generous union-find for recall, average-linkage splitting
inside each blob, then recursive tightening for anything still oversized. See
`perspekt_pipeline.clustering.grouping`.

This is why the benchmark's F1-optimal threshold was misleading on its own: it
scored *pairs*, and pair quality does not imply cluster quality.

### 2. Title + teaser is too weak a signal, which reopens the token limit

After splitting, 13 stories cleared the newsroom gate. Nine are genuinely good
— Swiss asylum returns to Italy (5 outlets, DE/FR), the "Keine 50°C-Sommer"
climate alliance (DE/IT), Ukrainian drone strikes (DE/IT), and Travail.Suisse's
wage demand across **all three languages**. Exactly the product thesis, working.

Four are incoherent: three unrelated German briefs each, grouped because short
regional and sports items share generic phrasing.

Neither cohesion nor size distinguishes the bad ones. Mean intra-cluster
similarity for the junk `/woz-hausmitteilungen` cluster is 0.817, *higher* than
the genuinely good trilingual Afghanistan story at 0.757. The embedding of a
headline plus a 200-character teaser simply does not carry enough to tell
"three short German news briefs" from "three articles about one event".

The obvious fix is to embed the article body, which the analysis store already
holds — and **that reopens the 128-token limit this record dismissed**. The
dismissal was correct for what is embedded today and wrong as a permanent
judgement. If body text enters the embedding input, bge-m3's 8192-token window
stops being theoretical and becomes the deciding feature.

**Open, and the first thing Phase 2 tuning should settle:** re-run this
benchmark embedding `title + teaser + extracted body`, comparing mpnet
(truncated at 128 tokens) against bge-m3 (untruncated). At the time of writing
only ~100 of 1666 articles had full text, because `fetch_fulltext` works in
batches of 150 per hourly run and had not caught up. Re-evaluate once it has.

Switching costs one config change and one re-embedding backfill —
`VectorStore.ensure_collection` now detects a changed vector width and
recreates the collection rather than failing mid-run.
