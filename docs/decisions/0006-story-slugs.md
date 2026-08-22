# 0006 — Generating story slugs with a small LLM

Date: 2026-08-19
Status: **accepted — implemented 2026-08-22**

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


## Outcome

Implemented in `unbubble_pipeline.slugs.neutral_slug`, called at promotion only,
so no published slug changes (CLAUDE.md 6).

Measured against five real stories:

| before | after |
|---|---|
| `forderung-von-ex-minister-warum-der-ruf-nach` | `ex-verteidigungsminister-fedorow-fordert-neuwahlen-in-der-ukraine` |
| `vornamen-2025-noah-und-sofia-sind-die-beliebtesten` | `beliebteste-babynamen-schweiz-2025` |
| `neue-umfrage-neutralitaetsinitiative-droht-klares-nein-vor-allem` | `srg-umfrage-zur-neutralitaetsinitiative` |
| `une-avancee-majeure-en-vue-d-un-vaccin` | `erfolgreiche-mrna-impfstoffstudie-gegen-hautkrebs` |

The last row is the one this decision was really about beyond framing: the old
slug's language was whichever article happened to sit closest to the centroid,
so a story covered mostly in German could be filed under a French URL. Slugs are
now consistently German — not because German outranks the others, but because
the three language versions share one URL and it should not be a lottery which
language it lands in.

**Validation.** The model supplies wording only; `slugify` does the charset and
length work, so those cannot fail. The one real check is `invented_words`: a
place, person or number in the URL that no newsroom wrote is not correctable
later without breaking the link. It is scoped to capitalised words and numbers,
because German capitalises every noun and that covers exactly the proper nouns
at risk while leaving the model free to choose its own verbs. Matching allows a
five-character shared stem in either direction — a newsroom's "Grossbrand"
licenses "Brand", and its "vermisst" licenses "Vermissten". Getting that wrong
in the first draft rejected a good slug and fell back to a French headline, which
is how the rule got measured rather than assumed.

Any failure — model down, invented word, empty result — falls back to the old
centroid-headline slug. A story must still get a URL when inference is
unavailable.
