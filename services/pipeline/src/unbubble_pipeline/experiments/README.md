# experiments

Scripts that were written to settle a question, ran, and settled it. They are
kept because a decision record is easier to trust when the code that produced
its numbers is still readable, and quarantined because **they are not part of
the pipeline**: no Dagster asset, API route or scheduled job imports this
package, nothing here is covered by the guarantees the rest of the service
makes, and any of them may break the next time a dependency moves.

Read the decision first. The script is the appendix, not the answer.

| Script | Question it answered | Record |
| --- | --- | --- |
| `article_kind.py` | How well one model call sorts articles into report, perspective and discard, and what a fortnight looks like sorted; its labels are the prompt's regression suite | `docs/decisions/0023`, `docs/evaluations/2026-09-30-article-kind.md` |
| `export_pool.py` | Which multilingual embedding model, at which threshold | `docs/decisions/0002` |
| `framing_eval.py` | Whether an evidence-first framing card can be verified well enough to publish | `docs/decisions/0007`, `docs/evaluations/2026-09-06-verifier-models.md` |
| `prompt_ab.py` | Whether the tagged prompts of 0018 write better or worse than the ones they replaced, on the same stories | `docs/decisions/0018`, `docs/evaluations/2026-09-24-tagged-prompts-ab.md` |
| `provider_check.py` | Does a freshly deployed release actually reach all three inference providers | `docs/runbook.md` |
| `replay_tracking.py` | How many stories a week of real articles becomes under track-then-discover, against production's result over the same articles | `docs/decisions/0011`, `docs/evaluations/2026-09-14-track-then-discover-replay.md` |

## Two of these are still invoked, and that is deliberate

`make benchmark-pool` runs `python -m unbubble_pipeline.export_pool` and the
release script runs `python -m unbubble_pipeline.provider_check`. Both paths
still work: a one-line module at the package root forwards to the script here,
so moving the code did not require editing a Makefile or a deploy script. The
`provider_check` canary is genuinely operational rather than research — it is
here because it belongs to the same closed provider question, and it is the one
script in this directory that should keep working.

## `framing_eval.py` is frozen

It reads three private names out of `unbubble_core.llm.client`:
`_completion`, `_unfence` and `_json_schema_format`. That is not an oversight,
and it is not fixable by swapping in `structured()`, because the experiment
needs exactly what the public surface deliberately hides:

- it **prices the call before making it**, from the byte length of the rendered
  `response_format`, and refuses to proceed past a USD 0.20 reservation;
- it records an `llm_call` row for answers that **failed** validation or came
  back with a non-`stop` finish reason, which is most of what the experiment
  was measuring;
- it reports `finish_reason` and reasoning-token counts, which `structured()`
  does not return because nothing in the pipeline acts on them.

`structured()` raises on invalid output, records nothing, and retries once.
Rewriting the script on top of it would silently change the numbers in the
record above, so the script is frozen at the contract it was written against:
**if `unbubble_core.llm.client` changes those three names, this script stops
working, and that is the correct outcome** — it should then be rewritten
against the public surface by whoever needs to re-run it, and the new numbers
recorded as a new evaluation rather than compared with the old ones.
