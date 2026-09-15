# The revision loop on the day's raised stories

Date: 2026-09-15, evening. The loop of decision 0013, run on the local copy
of production against the stories the deployed reviewer had raised that
afternoon, with the production model and the work-package-2 prompts. Nothing
was written back; the run was rolled back after counting.

## Setup

19 stories, every one raised at 15:12 with at least one grounded block whose
sentence could be located. For each: the blocks rebuilt from the stored
verdicts, one revision round (writer conversation continued for body text,
card conversation continued for findings inside a card), a fresh review of
the revised drafts, and a second round where the reviewer still blocked.

## Result

| | Stories |
| --- | --- |
| raised going in | 19 |
| approved after one round | 6 |
| approved after two rounds | 5 |
| still raised after two rounds, to a person | 7 |
| nothing revisable (every revision discarded) | 1 |

62 revisions were kept and 10 discarded by the contract check, most of the
discards single cards whose rewrite touched more than the flagged sentence.
Perspective cards were where the work was: 62 cards revised against a
handful of body sentences, which matches the morning's count of what the
reviewer blocks.

So 19 stories for a person became 8, at two model calls per revised language
per round, and the seven that remain carry sentences two rounds could not
fix -- the ones worth a person's minute.

## What to watch

- The reviewer reads the revised text afresh and sometimes finds new things
  on the second pass (one story went from two blocks to three). The bound of
  two rounds is what stops that becoming a conversation with itself.
- The measure after deploy is `approved_after_revision` against `raised` in
  the triage asset's metadata, and the `revision_round` on each verdict.
