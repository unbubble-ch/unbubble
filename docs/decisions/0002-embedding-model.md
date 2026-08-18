# 0002 — Cross-language embedding model

Date: 2026-08-18
Status: **open — this decision blocks Phase 2**

## Context

Cross-language clustering is the riskiest technical component of the product.
A German and a French article about the same event have to land close together
in vector space, or the central feature — showing a Lausanne reader how Zurich
framed the same story — does not work at all.

This is a measurable question, and CLAUDE.md 4.3 requires it to be measured
*before* anything is wired up.

## Decision

Deferred until the benchmark runs. Nothing in the codebase presumes an answer:
the model name is `PERSPEKT_MODEL_EMBEDDING`, the vector width is
`PERSPEKT_EMBEDDING_DIM`, and every call goes through litellm, so switching
providers is a config change and a re-run of the `embed` asset.

## Benchmark protocol

1. Hand-pick ~30 story pairs across DE/FR/IT that are known to be the same
   event, plus a set of confusable near-misses (same topic, different event) —
   without those, a model that maps all politics coverage close together looks
   excellent and is useless.
2. Compare, on cross-language retrieval:
   - whatever Infomaniak's AI API offers (preferred: keeps the stack Swiss),
   - BGE-M3,
   - multilingual-e5-large.
3. Report recall@1 and recall@5 for each language pair, and the margin between
   true pairs and near-misses. The margin matters more than raw recall: it is
   what a similarity threshold has to sit inside.
4. Record the numbers in this file and set the status to accepted.

BGE-M3 self-hosts on CPU or a small GPU if the Infomaniak option underperforms.
Losing "inference stays in Switzerland" for embeddings is a real cost and should
be weighed explicitly rather than defaulted away.

## Consequences

Until this is decided, `embed`, `cluster_stories` and `story_gate` are
scaffolded but not implemented. They log that they are unimplemented rather
than failing, so the rest of the pipeline still runs end to end.
