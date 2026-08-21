# 0007 — Apertus via the Public AI Inference Utility

Date: 2026-08-19
Status: accepted for development; revisit for production

## Context

CLAUDE.md 4.2 names the Infomaniak AI API as the primary inference provider and
the Public AI Inference Utility as fallback. No Infomaniak key exists yet. A
Public AI endpoint is now configured, serving
`swiss-ai/apertus-v1.5-70b-thinking` — the full 70B, which the plan wants for
Stage 2 synthesis and which will not fit on a laptop GPU.

## What was verified

Live, against the real endpoint:

* **It works.** ~2s for a short call, ~8-9s for a full synthesis, ~2,500 tokens
  per trilingual synthesis. Fast enough that synthesis is not the bottleneck.
* **Trilingual output is genuinely good.** DE, FR and IT syntheses of the same
  Travail.Suisse story all produced the required structure: shared facts,
  per-newsroom framing, and a blind-spots section that named plausible gaps.
* **Stage 1 extraction works** through `LlmClient`, including one-line gists in
  all three languages from a single German source.
* **"Thinking" does not leak.** No `<think>` blocks in `content`; the
  `reasoning` field is present in `provider_specific_fields` but null.

## Four things that needed fixing

1. **`response_format: {"type": "json_object"}` is rejected** with a 400. The
   gateway requires `json_schema`. That is better anyway — the server enforces
   the shape instead of trusting the prompt. `strict` must stay false, because
   strict mode rejects the `$defs`/`$ref` Pydantic emits for nested models.
2. **The grammar engine cannot compile `propertyNames`**, which Pydantic emits
   for any `dict[Enum, str]`. `ArticleExtraction.gists` was such a dict; it is
   now an explicit `Gists` model with `de`/`fr`/`it` fields, which states the
   trilingual requirement rather than hoping for it. A defensive pruner strips
   unsupported keywords from any schema before sending.
3. **Cloudflare rejects default client signatures** with error 1010. Any honest
   agent string passes, so inference calls now send the same `UnbubbleBot`
   agent as the crawler. Note for the record: a browser user-agent also works,
   and we deliberately do not use one — CLAUDE.md 2.1's rule against
   masquerading is about honesty, not only about publishers.
4. **~965 tokens of system prompt are injected on every call** by the gateway.
   Measured: a one-word user message reports 967 prompt tokens. Two
   consequences. Cost accounting must expect the overhead, and — more
   importantly — **there is a system prompt in front of ours that we do not
   control and cannot read.** For a product whose guardrails are built on
   precise instructions ("never render a verdict", "return JSON only"), that is
   a real caveat. It is acceptable for development. Before launch, prefer a
   provider where the full prompt is ours.

## The finding that mattered most

The first live synthesis attributed an **RTS quote, in French, to SRF**. It
reproduced in all three languages.

That is the failure mode CLAUDE.md 7.3 calls the worst possible one, and the
guardrail as written did not catch it: quotes were checked against the *pooled*
text of all sources, so a real sentence moved from one newsroom to another
passed. `validate_synthesis` now takes sources keyed by outlet slug and checks
each quote against the extract of the outlet it is attributed to, reporting
explicitly when a quote "actually belongs to" a different one.

With that fixed, all three syntheses of the test story were correctly
**rejected** — for misattribution and for exceeding the 25-word quote cap in
every language. Which is the designed behaviour: the story would publish from
extracts with "Zusammenfassung folgt" rather than publishing a synthesis that
puts words in a newsroom's mouth.

The lesson for Phase 3 is that quote handling is the weak point of the current
prompt, not the structure. Structure came out right every time.

Also worth noting: one perspective claimed RTS "centre l'attention sur la
politique européenne" for a story about wages. No mechanical check can catch a
plausible-but-unfounded framing claim, which is exactly why CLAUDE.md 7.4
requires human review before auto-publish.

## Configuration

`OPENAI_API_BASE_URL` and `OPENAI_API_KEY` are read directly as aliases for
`llm_api_base` / `llm_api_key`, since that is what an OpenAI-compatible gateway
hands you. Everything still goes through litellm, so moving to Infomaniak is a
config change.
