# Embedding benchmark

Answers the question CLAUDE.md 4.3 says must be answered before any clustering
code is written: **which embedding model puts a German and a French article
about the same event close together?**

## The data

`benchmark.json` holds 36 real articles ingested by the pipeline, hand-grouped
into 10 events, plus 9 distractors. It yields 42 cross-language positive pairs.

The grouping came from named-entity overlap and human reading — deliberately
not from embeddings, which would make the benchmark circular.

The distractors matter as much as the positives. Several are different Trump
stories, and two are different Meta stories. Without them, a model that maps
all political coverage into one blob scores beautifully and is useless in
production, because the threshold has nowhere to sit.

## Regenerating the retrieval corpus

`pool.json` is the haystack that retrieval is scored against. It is git-ignored:
it is a bulk snapshot of scraped article text and has no business living in the
repository. Regenerate it from the database with:

    make -C ../.. benchmark-pool

Without it the benchmark still runs, but retrieval is scored against 45
documents and every model looks perfect. That is how the first run produced
recall@1 = 1.00 across the board, which measured nothing.

`benchmark.json` (the hand-labelled ground truth) and `results.json` (the
evidence behind the decision) *are* committed.

## Running it

```bash
uv run --project tools/embedding-benchmark python tools/embedding-benchmark/benchmark.py
```

Downloads a few GB of model weights on first run. Uses CUDA when available.

## What it reports

* **recall@1 / recall@5** — for each article, does a same-event article in
  another language appear in the top k?
* **separation** — mean positive similarity minus mean hard-negative
  similarity. This matters more than recall: it is the room a threshold has
  to live in.
* **best F1 and the threshold that achieves it** — this feeds
  `PERSPEKT_CLUSTER_SIMILARITY_THRESHOLD` directly.
