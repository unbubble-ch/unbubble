# Prompts

Prompt files are versioned artefacts, not string literals in code.

`unbubble_core.llm.prompts.load_prompt` returns the template together with a
sha256 prefix, which is written to `synthesis.prompt_version`. That means:

* every synthesis row records exactly which prompt produced it;
* improving a prompt ships as a **new file** (`synthesis_v2.md`) and a backfill
  that generates version n+1, leaving version n and its reviews intact;
* whether v2 actually beat v1 is decided by the review scores in
  `synthesis_review`, not by how the new prompt reads.

Never edit a prompt file in place once it has produced published output.

## review_v1.md

The triage reviewer (`synthesis/triage.py`). Reads the three language versions
of a synthesis against the Stage 1 extracts and the coverage list and returns,
per language, `block` and `note` issues plus a one-line German summary. A story
with no `block` issue in any language is published without a human; the rest
go to Telegram with the summary and issues at the top of the card. Placeholders:
`headline`, `coverage`, `extracts`, `syntheses`.

## Cache-friendly ordering (2026-08-28)

`extract_v3`, `synthesis_v4` and `perspective_v2` are their predecessors with
one structural change: everything that varies per call sits at the **end**.
The instruction prefix is byte-identical for every article (extraction) and
for the three language calls of one story (synthesis, perspectives), so a
provider's prompt cache can serve it. `llm_call.cached_prompt_tokens` records
whether it does; `make health` prints the hit share.

Scaleway follow-up (2026-09-05): `perspective_v3` and
`translate_headline_v2` keep all examples before the input data and the target
language after it. Schema correction history is appended to the original
messages, preserving their prefix. Stage 2 records both the main and perspective
prompt hashes so either change selects new drafts. Cache hits are automatic and
not guaranteed; do not add unsupported cache-control parameters or pad prompts
solely to increase cached-token counts.

The Scaleway perspective canary returned unfinished JSON with `json_schema`
but a complete 70-token paragraph with `json_object` for the identical prompt.
Perspective calls therefore use JSON-object mode on Scaleway, retain Pydantic
validation and retries, and have a 512-token output ceiling. Other providers
retain schema mode. Three language canaries passed; two reported 1,024 cached
tokens out of 1,284 input tokens. This small sample proves cache compatibility,
not a guaranteed savings rate.

## synthesis_v5 (2026-08-28)

v4 with one change: the insight no longer opens by re-telling the event. On the
page the abstract stands directly above it and already does that, so the first
sentence of nearly every insight repeated the abstract. The first sentence now
has to name a newsroom and a difference; facts may be referred to when a
difference turns on them, never restated. `validation` warns (one corrective
retry) when the insight's opening sentence largely repeats the abstract.
