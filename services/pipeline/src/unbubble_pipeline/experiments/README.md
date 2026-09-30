# experiments

Scripts that were written to settle a question, ran, and settled it. They are
kept because a decision record is easier to trust when the code that produced
its numbers is still readable, and quarantined because **they are not part of
the pipeline**: no Dagster asset, API route or scheduled job imports this
package, nothing here is covered by the guarantees the rest of the service
makes, and any of them may break the next time a dependency moves.

Read the decision first. The script is the appendix, not the answer.

A script leaves this directory when the question behind it is closed and no
plan would re-run it. Its record keeps the numbers, and git history keeps the
code that produced them: the framing verifier experiment behind
`docs/evaluations/2026-09-06-verifier-models.md` is read that way.

| Script | Question it answered | Record |
| --- | --- | --- |
| `article_kind.py` | How well one model call sorts articles into report, perspective and discard, and what a fortnight looks like sorted; its labels are the prompt's regression suite | `docs/decisions/0023`, `docs/evaluations/2026-09-30-article-kind.md` |
| `article_kind_stage2.py` | What placing articles by kind changes: which published stories would still be founded, how many perspectives are linked and how many question-anchored debates form | `docs/decisions/0023`, `docs/evaluations/2026-09-30-article-kind-stage2.md` |
| `export_pool.py` | Which multilingual embedding model, at which threshold | `docs/decisions/0002` |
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
