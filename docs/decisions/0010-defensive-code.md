# 0010 — Failures are loud; every swallow is approved in writing

**Date:** 2026-08-27 · **Status:** accepted

## Context

The owner's rule, verbatim: *"I hate when things silently go wrong and instead
of erroring, it just carries on without me ever seeing anything."* The week of
23–27 August produced the case study: four zombie Dagster runs held the
scheduler for four days while every health signal stayed green, because the
manual runs that masked the outage kept freshness metrics perfect and the only
detector (`make health`) had no one running it.

A full audit of production code (`packages/core`, `services/pipeline`,
`services/api`) classified every `except`, every defaulted `.get`, every
`or ""`, every early `return`/`continue` on a missing value, and every service
response consumed without a shape check. Counts: **49 swallows** (an error or
misconfiguration hidden, execution continuing as if fine), **72 silent
degradations** (a defensible fallback with no signal), **127 legitimate
optionalities** (domain facts that may genuinely be absent).

## Decision

1. **A misconfiguration fails at startup.** `Settings` refuses localhost
   defaults outside `local`, a fallback provider without a key, a review bot
   with an empty allow-list, and a missing Sentry DSN unless
   `allow_missing_sentry` is set on purpose. The API refuses to boot unless the
   database answers, the migration head matches, and stories and reference data
   exist (`assert_ready`, also served as `/ready` → 503).
2. **A service response is checked for shape, not trusted.** Embedding vectors
   are counted and dimension-checked; reranker results must cover every
   candidate; a missing `usage` block makes a model call an error, because an
   unpriced call reads as free and disarms the spend cap.
3. **An asset that achieved nothing is red.** Every poll, fetch and LLM asset
   raises when it attempted work and none succeeded, or when every selected
   item was skipped for a prerequisite. An empty seven-day clustering window is
   an outage, not a quiet day.
4. **Per-item degradation is counted, never dropped.** Vanished rows,
   unvectorised members, undated sitemap children, dropped sections, stripped
   lean claims, unreadable robots.txt — each is a number in the run's metadata
   or a `warning` in its log, and the totals reach `make health`.
5. **`BLE001` (blind `except Exception`) is a lint error.** Each remaining
   blind catch carries `# noqa: BLE001  # <why it is safe, and where it is made
   visible>`. That comment is the approval; a new one without it fails CI.
6. **"Unreadable" is not "forbidden".** robots.txt that cannot be read raises
   `RobotsUnreadableError` (still fail-closed) and is counted apart from a real
   publisher refusal, which is recorded permanently.

## Approved to swallow

These are the classes the audit marked LEGIT, kept deliberately:

- **Domain optionality**: an outlet fög never measured (`lean_of` → `None`,
  never folded into centre); `lean_spread` below two data points; a missing
  headline translation; a gist not yet written; an article with no
  publisher-nominated image; nullable ownership research fields.
- **Deliberate product switches**: `display_preview_images`,
  `cluster_entity_boost = 0.0`, pacing at 0 with the rate-limit retry intact.
- **Counted per-item dead-letters**: one feed failing (recorded on the row,
  escalated by health at three); one article's extraction failing (recorded
  in `llm_call`, dead-lettered, and the asset raises if *all* fail); one
  newsroom's perspective paragraph failing (recorded, counted).
- **Health probes** returning `False`/503 instead of raising — that is their
  job.
- **Guardrail abstentions** documented in `validation.py`: ambiguous outlet
  names (`Blick`, `Republik` as a country), langid abstaining on short text.

## Consequences

- `Settings()` can now raise on import in a misconfigured environment. That is
  the intent; the message names the variable.
- Some tests flipped from asserting silence to asserting the error
  (`test_unparseable_input_raises_rather_than_yielding_nothing`,
  `test_unreadable_robots_fails_closed`).
- A blank `.env` on a fresh production host fails fast instead of pointing at
  `localhost` and reading as "the service is down".
- The reranker cosine fallback (`rerank_enabled`) is deleted rather than
  guarded; the only correct behaviour when the reranker is down is to fail.
