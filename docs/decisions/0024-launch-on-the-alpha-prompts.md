# 0024 — The public launch writes with the private-alpha prompts

Date: 2026-09-30
Status: accepted — the owner's decision of 2026-09-30

## Context

Stage 2 had two prompt sets, chosen by `UNBUBBLE_RELEASE_POLICY`. The
`reviewed` set wrote the comparison with `synthesis` and each newsroom's card
with `perspective`, from that article's Stage 1 extract. The `private_alpha`
set reads the article a second time in Stage 1 for its framing findings
(`framing_evidence`), writes the card from those findings alone
(`framing_perspective`) and the comparison with `synthesis_alpha`. The same
setting also chose the publication gate: `reviewed` holds a validated draft
for a person, `private_alpha` publishes it and records the review as advisory.

Production runs `private_alpha` (docs/runbook.md), so every published story
was written with the alpha set, and so was the tagged-prompt A/B of decision
0018, which refused to run under any other policy. The `reviewed` set was
kept as the prompt set of the public product, and the only runs it still got
came from the code default: the test suite, and a developer machine with no
policy set. Those runs wrote with prompts no reader saw.

## Decision

The owner decided on 2026-09-30 that the public launch uses the private-alpha
prompts and keeps a publication gate.

1. **The alpha prompts are the only Stage 2 prompt set.** `synthesis.md` and
   `perspective.md` are removed, and with them the extract-only card request.
   Every article gets its framing findings in Stage 1, whatever the release
   policy.
2. **The publication gate stays a choice.** `UNBUBBLE_RELEASE_POLICY` now
   decides only how a validated draft is released: `reviewed` (the code
   default, fail-closed) waits for a person, with `review_auto_publish` as the
   existing opt-in; `private_alpha` releases it and keeps the review advisory.
   Human review before publication remains available for the launch.
3. **The prompt files keep their names.** `synthesis_alpha.md` is no longer a
   variant of anything, but nothing a reader sees depends on the file name:
   `/ai` shows each prompt under a translated title, and a stored
   `prompt_version` is a hash over the files' contents.

## Consequences

- Tests and local development write with the same prompts as production. The
  gate is the one place they still differ by default, on purpose: a missing
  variable must never opt a deployment into publication.
- Stage 1 makes the framing call for every article outside production too, the
  call production already makes.
- The `prompt_version` production stores does not change, because the hash
  covers the same files in the same order as before. Rows written by the
  removed set resolve through `unbubble-pipeline prompts --history`.
