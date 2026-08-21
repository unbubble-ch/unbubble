# 0006 — Generating story slugs with a small LLM

Date: 2026-08-19
Status: **open — deferred to Phase 3**

## Context

A story's slug is its permanent public URL. It must never change once
published (CLAUDE.md 6), it is language-neutral, and it is the thing people
paste into chats and search results.

Today it is derived from one member article's headline: the one closest to the
cluster centroid, with rolling digests and live tickers deprioritised. That
works, but it is fundamentally a workaround. Two problems remain:

1. **A story has no single headline.** Naming it after one outlet's framing is
   exactly the thing this product exists to avoid. `/drohung-gegen-oman-trump-
   bellt-weil-er` takes Tages-Anzeiger's editorial voice as the canonical name
   for a story that also contains NZZ, Watson and RSI.
2. **The digest heuristic is a regex** (`_DIGEST_HEADLINE`) that needs
   extending every time an outlet invents a new roundup format.

## Proposal

Generate the slug with a small Apertus model from the cluster's headlines: a
short, neutral, language-neutral description of the *event*, not of any one
article. This is a good fit for Apertus Mini — it is exactly the "cheap
classification" workload CLAUDE.md 4.2 assigns to the small model.

## Why this is deferred rather than done now

Slugs are permanent public URLs, so an LLM in this path needs the full Phase 3
machinery, not a quick call:

* **Mechanical validation** in the spirit of CLAUDE.md 7.3 — charset, length,
  language-neutrality, no invented proper nouns, uniqueness against existing
  slugs — plus a deterministic fallback to today's centroid headline when
  validation fails. A story must still get a URL when the model is down.
* **Prompt versioning and cost logging**, which Phase 3 sets up.
* **Serving Apertus**, which Phase 3 stands up properly. Doing it now would
  mean building half of Phase 3 as a side quest, and generating a permanent URL
  from an unvalidated model call is precisely the kind of shortcut that is
  expensive to undo.

## Note on the suggested model

`swiss-ai/Apertus-v1.1-1.5B-Instruct-MLX-INT4` is an **MLX** build. MLX is
Apple's array framework for Apple Silicon; those weights will not load in vLLM
on the CUDA box. The same checkpoint in a standard or GPTQ/AWQ form is the one
to use here — worth confirming against the `swiss-ai/apertus-mini` collection
when Phase 3 picks the serving stack.

Suggested sampling settings to start from, per the model card: `temperature=0.8`,
`top_p=0.9`. For slug generation specifically, expect to want something much
cooler — a URL should be the same every time the same cluster is named, and
0.8 is a creativity setting.

## Until then

`unbubble_pipeline.slugs` and `_lead_article` hold the current behaviour, and
`_DIGEST_HEADLINE` is documented as a heuristic to extend as needed.
