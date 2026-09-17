# 0015 — Prompt instructions are English; output language is named

Date: 2026-09-16
Status: accepted

## Context

Thirteen of sixteen prompt files were English. Three — `review.md`,
`revise.md`, `revise_perspective.md` — were written wholly in German.

The split was not arbitrary, but the rule behind it was never written down, so
from outside it read as drift. The three German files are exactly the ones in
the human-operator loop: `review.md` produces a `summary` and per-issue `text`
that a person reads on the Telegram review card and in
`python -m unbubble_pipeline.review`, and `revise.md` /
`revise_perspective.md` interpolate those same German sentences into the
writer's next conversation turn. Each file had been written in the language of
its own output.

Two things were wrong with that.

**It conflated the language of the instruction with the language of the
artefact.** A prompt can be English and still require a German field. Not
separating the two is what made one directory look like two conventions.

**One case was a real risk, not only untidy.** `revise.md` revises the French
and Italian versions as well, ending «Gib das vollständige JSON … in derselben
Sprache wie zuvor.» So a French paragraph was rewritten under German
instructions quoting a German finding about a French sentence. The revision
loop was measured on 19 stories
(`docs/evaluations/2026-09-15-revision-loop-sample.md`) but counted approvals
per *story*, not per language, so nothing on record says whether FR and IT
revisions come out as well as DE ones. The mixed-language context was an
unmeasured variable in the least-observed path in the pipeline.

Publishing the prompts on `/ai` made the question public as well as internal:
a reader who can see all sixteen files will ask why three are different.

## Decision

Prompt instructions are English. A prompt that produces text names its output
language explicitly, and a field that must be in another language says so and
says why.

`review.md` therefore still requires German `text` and `summary`, in an English
sentence that states the reason — a person reads them. The revision prompts
still receive German findings, and now say so rather than matching them.

## Consequences

Cheap, which is why it could be done at all. `ReleasePolicy.prompt_version()`
is `synthesis + perspective + debate + input-policy`; `review.md`'s hash is
stored on the verdict rather than on the synthesis, and `revision.py`
deliberately discards its digest (`template, _digest = load_prompt(...)`).
Editing these three files re-selects no story and re-writes nothing. Editing
`synthesis.md` would have.

What this does not do is *measure* the thing that motivated it. Whether FR and
IT revisions improve under English instructions is a question for a per-language
count on the next revision-loop sample, not something this record may claim.
