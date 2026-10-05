# 0033 — A follow-up's headline names its own step

Date: 2026-10-05
Status: accepted. The owner chose the approach and the rollout on 2026-10-05.

Builds on [0032](0032-evolving-subjects.md), whose subject blocks put a
subject's stories side by side.

## Context

Side by side, a subject's stories showed what had long been true one at a
time: a later step's headline repeated the first step's. Every article on a
later step recaps the first one, and the writer named the story from its
articles. Two Tennessee stories were both headed «… Hinrichtung in Tennessee
löst Debatte über Todesstrafe aus»; the story of the Flydubai co-pilot having
planned the attack was headed «Angriff im Cockpit eines Flydubai-Flugs nach
Tel Aviv», like the attack itself.

## Decision

- **The writer sees the subject's earlier headlines.** The input snapshot
  carries up to four earlier published stories of the story's subject, each
  with its headline in every language and its date (`prompting.earlier_steps`).
  Each language's writer reads them in its own language (rule 5). Event
  stories and debates both get them.
- **The headline names what this story adds.** The prompt says so, forbids
  reusing an earlier headline's wording for the same thing and forbids
  filler like «neue Details», and asks a dispute to be called one.
- **A guardrail asks for one more attempt** when the headline opens with
  filler or repeats an earlier step above 0.80 word overlap. It never
  vetoes: a weak headline is not a false one, and a veto would hold a new
  story back entirely (rule 8). The miss stays on the record as
  `headline_warnings` for the reviewer and the quality report.
- **Every live story is rewritten under the new prompt** (the owner's
  choice over a capped rollout). The prompt hash makes all 218 live stories
  eligible; at the last three days' rates that is about $10, spread over the
  off-peak windows under the existing cooldowns, plus a burst of review
  cards.

## Not decided here

A story whose writer finds nothing new to name is likely a duplicate of the
earlier step. Flagging it to the operator needs an output field and a line
on the review card; it is left for a separate change.

## Measured

[Evaluation](../evaluations/2026-10-05-follow-up-headlines.md): on 28
follow-up stories of the production copy, about 11 headlines better, 12 the
same and 4 slightly vaguer, and none repeating an earlier step.
