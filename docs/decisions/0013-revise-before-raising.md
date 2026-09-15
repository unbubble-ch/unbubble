# 0013 — A raised story goes back to the writer before it goes to a person

Date: 2026-09-15
Status: accepted — decided with the owner on 2026-09-15, implemented the same day

## Context

Since decision 0011's grounding rule, every blocking finding of the triage
reviewer quotes the sentence it objects to. Read one by one on the first day
at that rule (docs/evaluations/2026-09-15-triage-second-pass.md), the findings
that survive the reviewer's own fixes are the writer's, and they are local: a
perspective card that contradicts the extract it was written from, an insight
sentence that generalises over all texts and is refuted by one, a count that
is off by one. 29 of 32 stories were raised; a person with very limited time
cannot read 29 an hour, and under the private-alpha policy the text is
published before the review anyway.

What happened to a raise until now: after a three-hour cooldown the story was
synthesised again from the same prompt, up to twice, without the draft or the
findings — a fresh draw, not a correction. The client already answers a
schema violation the other way, by appending the model's answer and the
validation error to the same conversation, and DeepSeek's cache prices a
recurring prefix at a fiftieth of a fresh one.

## Decision

1. **A raise is answered by the writer first.** The writer's conversation is
   continued: system prompt, the input it saw, its draft as the assistant
   turn, then the reviewer's quoted sentences with their reasons as the next
   user turn (`prompts/revise.md`). The instruction is to change those
   sentences — reword them so the source supports them, or delete them — and
   nothing else. The result is persisted as the next version of the same
   prompt and source revision, and reviewed again.
2. **A finding inside a perspective card is answered in that card's
   conversation**, the one that wrote it from one article's framing findings
   (`prompts/revise_perspective.md`). Cards are written in isolation on
   purpose; their revision keeps that.
3. **The contract is checked.** Every flagged sentence must have left the
   text; at most two other sentences may have changed; unless every sentence
   was flagged, at least one must survive. A revision outside that is
   discarded and the original stands.
4. **At most `review_revision_rounds` rounds (2)**, then the story is raised
   to a person with the surviving sentences on the card. The blind retry after
   a cooldown is removed; one mechanism answers a raise.
5. **The same model reviews and revises.** The owner's judgement: it is a new
   task with a new structure, and a model can fix its own output. The reviewer
   stays a separate call for now because it reads all three languages at once
   and its verdicts are already grounded; folding it into the writer's
   conversation is a later, measured step.
6. **The reviewer reads the insight.** Found while building the contract
   check: `output_md`, the card a person reads, never carried «Was auffällt»,
   so the reviewer was shown everything but the flagship paragraph and a block
   quoting it was demoted as ungrounded. One rendering now serves the prompt
   and the grounding.

## Consequences

- Cost: a revision turn re-sends a mostly cached prefix and writes about the
  same output as a draft, roughly a quarter of a cent per language per round
  against about two cents for a full re-write of the story. Rounds and
  outcomes are counted in the asset's metadata (`approved_after_revision`,
  `raised_after_revision`) and each verdict records its `revision_round`.
- Under the private-alpha policy a passing revision becomes the next release
  within the same run, so a corrected text reaches readers within the hour.
- Measured before deploy on the copy
  (`docs/evaluations/2026-09-15-revision-loop-sample.md`): of 19 stories the
  reviewer had raised that afternoon, 6 were approved after one round and 5
  after two; 7 remain for a person; 10 of 62 revisions were discarded by the
  contract. After the first week: the same numbers from production.
