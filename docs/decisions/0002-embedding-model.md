# 0002 — Cross-language embedding model

> **Status update, 2026-09-11 — the header below is no longer what runs.**
> The 2026-08-24 addendum in this file ("Answered: body text reverses the
> decision") is the operative part: production embeds with **`bge-m3`** at 1024
> dimensions over title, teaser and the first 4000 characters of body, served by
> OVHcloud's `/api/text2vec` endpoint. `Settings.model_embedding`,
> `Settings.embedding_dim` and `Settings.embedding_body_chars` in
> `packages/core/src/unbubble_core/config.py` are the authority, and
> `.env.example` shows the live endpoint. The decision line is kept unedited
> because that is how these records work; read this file top to bottom and the
> addenda win.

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

The mechanism is kept (`cluster_entity_boost`, `unbubble_pipeline.clustering.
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
`unbubble_pipeline.clustering.grouping`.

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

## Answered, 2026-08-24: body text reverses the decision

The re-run this record asked for is now possible -- 3440 of 5005 articles carry a
body, averaging about 790 tokens -- and it was run four ways so that model and
input are separated rather than confounded. Scored on the 72 hand-labelled pairs
in `threshold_labelled.json`, which are sampled across the score bands and are
therefore a harder set than the curated `benchmark.json` used above; the absolute
numbers are not comparable to the table above, the ordering is.

| combination | separation | usable band | best F1 | threshold |
|---|---|---|---|---|
| mpnet, title+teaser (in production) | 0.095 | −0.218 | 0.854 | 0.560 |
| mpnet, +body (truncated at 128) | 0.135 | −0.185 | 0.887 | 0.565 |
| bge-m3, title+teaser | 0.113 | −0.147 | 0.860 | 0.470 |
| **bge-m3, +body** | **0.169** | **−0.109** | **0.929** | **0.610** |

Two things follow, and the second is the larger one.

**Body text helps both models**, so the dominant factor is the input rather than
the architecture: mpnet gains 0.854 → 0.887 even while truncating at 128 tokens,
which says the first paragraph alone carries real signal. On identical input
bge-m3's edge is modest (0.860 vs 0.854). The decisive combination is body text
*and* a window able to read it.

**And it fixes the specific inversion this record warned about.** The concern
recorded above -- that a headline plus a 200-character teaser cannot tell three
short briefs from three articles about one event -- turned out to matter most for
something that did not exist when this was written: the `connectedness` ranking
that selects single-article stories, and the topic score behind `story_commentary`.
Ranking four boilerplate items (a free-tickets notice, WOZ house announcements, a
photo column, an events listing) against three reported pieces, by best cosine to
a 400-article haystack:

    mpnet, title+teaser    substance above boilerplate in  3 of 12   margin -0.126
    bge-m3, +body          substance above boilerplate in 12 of 12   margin +0.158

Under mpnet the ordering is *inverted*: "Aktuelles Angebot - Freikarten" scores
0.863, above every substantive article. That is not a threshold that needs
moving, it is a ranking that is upside down, and it explains junk appearing at
the top of every singleton-selection experiment.

**Status: mpnet remains in production.** Switching is a config change plus a
re-embedding backfill, but it also invalidates every threshold tuned against
mpnet -- `cluster_similarity_threshold` 0.52, `cluster_blob_threshold` 0.45,
`syndication_similarity_threshold` 0.95, `commentary_topic_min` 0.55,
`singleton_connectedness_min` 0.65 -- and the measured best threshold moves from
0.560 to 0.610 on the labelled set alone. Clustering with the old numbers against
new vectors would be worse than either configuration. The switch is therefore a
retune, not a swap, and is tracked as such rather than done in passing.

Two practical notes for whoever does it. Bodies live in `article_content`, the
analysis store; a vector derived from one is derived data and carries no
retrievable text, so the two-store rule in CLAUDE.md 2.2 is unaffected and the
Qdrant payload stays as it is. And bge-m3 defaults to an 8192-token window whose
attention exhausts a 7.6 GB card already hosting the embedding and reranker
services -- 1024 tokens covers the corpus mean with room to spare and is what
these numbers were measured at.

**Open, and the first thing Phase 2 tuning should settle:** re-run this
benchmark embedding `title + teaser + extracted body`, comparing mpnet
(truncated at 128 tokens) against bge-m3 (untruncated). At the time of writing
only ~100 of 1666 articles had full text, because `fetch_fulltext` works in
batches of 150 per hourly run and had not caught up. Re-evaluate once it has.

Switching costs one config change and one re-embedding backfill —
`VectorStore.ensure_collection` now detects a changed vector width and
recreates the collection rather than failing mid-run.

---

## Second addendum: rerankers solve what the embedding cannot

Prompted by the question "could we use rerankers here?", and measured rather
than assumed.

### Why it should help in principle

A bi-encoder compresses each article to a vector *independently*, so it can
never look at two texts together. A cross-encoder scores a pair jointly with
full attention across both. Our retrieval is already perfect at k=30, so
candidate generation is solved and the remaining problem is purely pairwise
discrimination — exactly what a cross-encoder is for.

### The measurement

59 within-cluster pairs from the real run, labelled by reading the headlines:
37 from stories that are genuinely one event, 22 from the junk clusters.

| scorer | real pairs | junk pairs | gap | F1 | accuracy |
|---|---|---|---|---|---|
| **cosine (current)** | +0.845 | +0.843 | **+0.001** | 0.77 | **0.63** |
| bge-reranker-v2-m3 (symmetric) | +0.835 | +0.032 | +0.802 | 0.97 | 0.97 |
| bge-reranker-v2-m3 (one-way) | +0.838 | +0.029 | +0.809 | 0.99 | 0.98 |
| mmarco-mMiniLMv2-L12 (symmetric) | +3.685 | −6.341 | +10.03 | 0.99 | 0.98 |

Cosine is **blind**: a gap of 0.001, and 63% accuracy against a 63% base rate,
which is the same as guessing "real" every time. This is the quantitative form
of the earlier observation that neither cohesion nor size separated the junk.

Crucially the reranker does not sacrifice the product. Split by language:

| slice | n | reranker | cosine |
|---|---|---|---|
| real, cross-language | 16 | 0.844 | 0.842 |
| real, same-language | 21 | 0.827 | 0.847 |
| junk, same-language | 22 | **0.032** | 0.843 |

Cross-language real pairs score as high as same-language ones. The worry that a
model trained on query→passage relevance would degrade on DE/FR/IT pairs did
not materialise for `bge-reranker-v2-m3`.

`mmarco-mMiniLMv2` scores best here but collapsed on the cross-language pair
benchmark (F1 0.32 vs 0.79). It is not robust across languages and is rejected
despite the headline numbers.

### Two apparent errors that are actually the labelling's

* The reranker's *weakest* "real" pair (0.017) is a German women's-rights
  feature against an Italian piece on Taliban isolation. Reading them, those
  are arguably not the same story — the reranker is right and the label wrong.
* Its *strongest* "junk" pair (0.705) is "Glarus eilt angeschlagener
  Standseilbahn zu Hilfe" against "Glarus spricht Sofortkredit für
  Standseilbahn Braunwald" — plainly the same event, buried inside a cluster
  labelled junk wholesale. The reranker would rescue it as a real story.

So the true numbers are, if anything, better than the table.

### Cost

Measured over one day (1077 articles, 6537 candidate pairs above 0.52):

| | full re-score | incremental hourly (~1680 new pairs) |
|---|---|---|
| GPU, symmetric (11 pairs/s) | 10 min | 2.5 min |
| GPU, one-way (22 pairs/s) | 5 min | 1.2 min |
| CPU, one-way (~2.5 pairs/s) | 44 min | 11 min |

Viable on a CPU-only VPS **provided scores are cached and only new pairs are
scored**. A pair's score never changes — the texts are immutable — so the cache
is trivially correct and the hourly cost stays bounded by new articles rather
than by window size.

### Consequence

The embedding decision above stands: the bi-encoder is the right *retrieval*
stage and its recall@30 = 1.00 is what makes reranking affordable, since only
~30 candidates per article are ever scored. The reranker is an added precision
stage, not a replacement.

It also likely removes the need to embed article bodies, which was the previous
addendum's proposed fix and would have forced a model change over the
128-token limit. Reranking is a smaller and better-evidenced intervention.

### Implemented, and what it did to the output

Reranking now sits between Qdrant retrieval and grouping. Measured on the same
day of news, before and after:

| | cosine edges | reranked edges |
|---|---|---|
| stories past the gate | 13 | 29 |
| cross-language | 5 | **18** |
| spanning all three languages | 2 | **9** |
| incoherent clusters | 4 | **0** |

The junk clusters — three unrelated German briefs each — are gone entirely, and
the stories that remain read like a real day of Swiss news: the Sport Schweiz
2026 study across 7 newsrooms in all three languages, asylum transfers to Italy
across 6, the neutrality initiative with Tamedia's syndicated copy correctly
collapsed, TWINT's new direct-debit feature in DE and IT, a Legionella outbreak
in Wetzikon across three German newsrooms.

More cross-language stories is not a coincidence: raising precision let the
blob threshold drop to 0.45, so genuinely related articles in other languages
reach the candidate set instead of being cut off by a threshold that had to be
high enough to suppress chaining.

Cost, measured on an RTX 2000 Ada: 11,631 candidate pairs in 3m49s (~51 pairs
per second, better than the 11/s estimated from `sentence-transformers`, since
the service batches). The second run over the same window took **3.6 seconds**
with zero model calls, because every pair was cached.

`cluster_blob_threshold` (0.45) now governs retrieval and `rerank_threshold`
(0.35) governs the decision. The old `cluster_similarity_threshold` survives
only for the `rerank_enabled: false` fallback path, which is documented as
inadequate and exists solely so the pipeline can run without the second
service.

A deliberate choice: if the reranker is unreachable the asset **fails** rather
than falling back to cosine. Silently degrading to a scorer that cannot tell a
story from a junk cluster would publish incoherent stories; failing leaves the
last good clustering in place.

---

## Third addendum: tuning on a larger sample, and a bug the tuning exposed

72 pairs were sampled across the score bands from 14,143 cached scores, hand
labelled by reading, and reweighted to the real distribution (stratified
sampling oversamples the ambiguous middle, so each labelled pair stands for
`band_population / band_sample` real pairs).

| threshold | precision | recall | F1 |
|---|---|---|---|
| 0.05 | 0.768 | 0.810 | **0.788** |
| 0.10 | 0.792 | 0.715 | 0.751 |
| 0.15 | 0.787 | 0.633 | 0.702 |
| 0.35 (previous) | 0.843 | 0.530 | 0.651 |
| 0.50 | 0.885 | 0.486 | 0.627 |

The old 0.35 was discarding roughly 47% of genuine same-event pairs. Note also
that the score is **not monotonic**: the 0.10–0.20 band is 78% same-event while
0.20–0.35 is only 56%. Treating the reranker score as a calibrated probability
would be a mistake.

### The bug: splitting still ran on cosine

Sweeping thresholds at the story level made something obvious that pair metrics
hid. The average-linkage split — added to break single-linkage chaining, when
edges still came from cosine — was still computing distances from **cosine
vectors**. So the reranker decided which articles belonged together and cosine
then quietly took them apart again:

| story | with cosine split | without any split |
|---|---|---|
| Kushner / Gaza (5 articles) | 2 clusters | 1 |
| Val Roseg carriage deaths (7) | 3 clusters | 1 |
| Hormuz / Oman (5) | 2 clusters | 1 |

But removing the split entirely let blobs return (127 articles in one cluster).
The fix is to split on the same signal that formed the links: distances now come
from reranker scores (`1 - score`), with never-retrieved pairs at maximum
distance, which is correct rather than merely convenient — retrieval already
judged them not to be among each other's nearest thirty.

### Result

With `rerank_threshold` 0.15 and `cluster_distance_cut` 0.90 (in reranker
distance, not cosine):

| | before tuning | after |
|---|---|---|
| stories past the gate | 36 | **54** |
| cross-language | 24 | **37** |
| all three languages | 9 | **14** |

Val Roseg now unifies 10 articles across 5 newsrooms in DE and IT; the Oman /
Hormuz story unifies the Italian coverage with the German. Spot-checking the
clusters whose slugs looked like digests found all of them coherent.

### Known misses, and why they are not threshold problems

Five genuine cross-language pairs score below any usable threshold:

| score | pair |
|---|---|
| 0.039 | *Plus de 3,5 tonnes de mercure retirées des sols du Haut-Valais* / *Belastete Böden in Raron – 3.5 Tonnen Quecksilber* |
| 0.041 | *Nahost: Jared Kushner versucht, US-Friedensplan zu retten* / *Netanyahu et Kushner discutent d'une supervision militaire* |
| 0.055 | *Incidente in Val Roseg, s'indaga per omicidio colposo* / *Patricia T. (67) sass in der Engadiner Todeskutsche* |
| 0.068 | *Tensione a Hormuz: colpita una nave* / *Trump veröffentlicht Karte von Hormus* |
| 0.085 | *Interventi a Olivone, in Vallemaggia e sul Gambarogno* / *Waldbrand am Monte Gambarogno* |

The first names "3.5 tonnes of mercury" in both headlines and still scores
0.039. These are reranker failures on short cross-language text, not tuning
errors; lowering the threshold far enough to catch them would admit large
amounts of noise. Three of the five end up in the right story anyway through
transitivity. The fix is more signal — body text — not a lower threshold.

Overall cross-language median for labelled same-event pairs is 0.472 against
0.512 same-language, so the reranker is not systematically weaker across
languages; it just fails hard on a few.
