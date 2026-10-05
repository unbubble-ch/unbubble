# Founding from articles that already have a place

Date: 2026-10-05. Corpus: the 199 event stories founded on production from
2026-10-01 06:25 UTC (check B began storing verdicts) to 2026-10-05 11:00 UTC:
182 published, 16 merged by an operator as duplicates, 1 candidate. Read
with SQL against stored `attachment_check` verdicts; no model call.

Answers, with numbers, the part of [0027](../decisions/0027-one-story-per-occurrence.md)
question 4 that the front page made urgent. On 2026-10-05 five of the 34
front-page cards were about Guy Parmelin.

## What happened

The second «Guy Parmelin tritt … zurück» story, founded 2026-10-03 05:15,
had eight founders: a photo gallery (report) and seven retrospectives and
columns (perspectives). Check B had called the gallery `commentary` on the
84-member core story at 17:44 the evening before. 0027's fix holds such a
report out of discovery only in the runs in which tracking proposes it
again. By the next morning the core had grown past its founding coverage,
tracking no longer proposed the gallery, and it founded the duplicate.

## The rule tested

An article does not found, or count towards founding, a story when check B
placed it (`commentary` or `same_event`) on an earlier story that still
stands, in a verdict stored before the founding. "Changed" below means the
founding falls below one report, or below three newsrooms from three or
more.

| Variant | Merged duplicates prevented (of 16) | Published stories changed (of 182) |
| --- | --- | --- |
| Reports only (the durable hold) | 6 | 0 (one story loses 1 of 7 founding reports) |
| Reports and perspectives | 13 | 14 |
| Reports and perspectives, a perspective exempt when a founding report was called `new_event` on the same story | 9 | 9 |

The perspective half was then followed past the founding moment: when
would the story's unplaced members have reached three newsrooms anyway?

- Of the 14 published stories it changes, 8 never would have. Among them
  are the 13th-AHV VAT proposal, the school-protest violence in France and
  the strike on a Kyiv bridge, all distinct occurrences.
- Of the 13 duplicates it prevents at founding, 8 would have founded
  anyway, 0.4 to 5 hours later.

This is optimistic for the rule, because a story's later members joined
partly because the story existed.

## Decision taken

The reports half is built (`commentary.reports_with_a_place`, read by
`cluster_stories` beside tracking's per-run hold). The perspective half is
not: for perspectives, check B's `commentary` covers "the occurrence or its
immediate subject", which is too wide to refuse a founding on, as 0027
already found with Putin at Valdai.

## What is left

Since check B's same-cycle revision went live (2026-10-03 10:00 UTC), four
duplicate foundings were merged:

- the Parmelin retrospectives, which the hold prevents;
- the Spanish housing columns, founded against a story from three days
  earlier;
- Dettling's withdrawal, founded twice 33 minutes apart;
- Freymond's withdrawal, whose reports check B called `new_event` against
  the Dettling story, so a check against fresh siblings would not have
  stopped it.

A check against stories founded in the preceding hours would have caught
one of the four.
