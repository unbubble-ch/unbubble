# Why the triage raised almost every story — 15 September 2026

## What it settled

The advisory review raised 98 to 99 % of stories on every day measured (146
of 148 on 13 September, 157 of 159 on 14 September, 92 of 92 on the morning
of 15 September). The question was whether the syntheses are bad or the
reviewer is. Mostly the reviewer: it was judging the perspective cards against
evidence it was never shown, misreading one sentence of its own instructions,
and filing "no problem" as a problem. Underneath it, one genuine defect in the
writer's input. All four are fixed in the PR this file belongs to.

## Method

A week of `synthesis_review` rows from production, copied with
`make sync-prod-db`: 13 076 blocking entries from the model reviewer. Each
entry's text was bucketed by keyword, then samples of each bucket were read
against the synthesis and the evidence the reviewer saw. Then 25 of the most
recently triaged published stories, all raised, were re-reviewed on the copy
with the same drafts and each version of the fixed reviewer.

## Results

Blocking entries in one week, by what they complain about:

| Complaint | Entries | Share | Reading of the samples |
| --- | --- | --- | --- |
| A region gap is claimed | 3 781 | 29 % | The writer said "keine Redaktion aus der Romandie" and the coverage list agreed. The reviewer's instruction "the coverage list describes the origin of the sources, not a restriction per version" was read as "the list permits no statement about coverage", and the correct sentence was blocked. |
| A card says something "not in the extract" | 2 350 | 18 % | The cards are written from Stage 1's framing findings (narrator voice, emphasis, attribution). The reviewer was shown key claims, frame and tone, never the findings, so it called the cards invented. |
| Quotes | 615 | 5 % | Mixed. |
| The entry itself says there is no problem | 503 | 4 % | "… ist korrekt; kein Problem." filed as `block`. Each one raised a story. |
| A newsroom has no card | 389 | 3 % | Paywalled sources with a preview only get no card by design. |
| Other | 5 438 | 41 % | Mostly card-versus-extract disagreements of the second kind; some genuine writer errors (a contradiction between "cinque morti" and "cinque feriti" invented; a claim about a person's dossiers the source does not make). |

Re-review of 25 raised stories on the copy, same drafts:

| Reviewer | Approve | Raise |
| --- | --- | --- |
| Production reviewer (recorded) | 0 | 25 |
| Framing findings and text basis shown, coverage rule restated, "no problem" sanitised | 3 | 22 |
| Plus: a block must quote the sentence it objects to, or it is a note | 9 | 16 |

The remaining raises split three ways. Three stories are the reviewer being
right about old syntheses: with the coverage list fixed (below) it now sees
watson Romandie under "Romandie" while the synthesis, written against the old
list, says the Romandie is empty. Several are cards written from a preview,
which the first wording of the new rule still let the reviewer block; the rule
now says outright that "only a preview was available" is never an issue. The
rest are content disagreements between a card and the framing findings, which
is what the reviewer is for.

**The genuine defect.** `coverage_breakdown` and the API's region map placed a
newsroom in the language of its group's representative article only. Watson
and watson Romandie are one newsroom, so the French masthead disappeared
behind the German one: the writer was told «Romandie: keine Redaktion», wrote
exactly that, and the page showed a watson Romandie card beside it. One rule
now counts a newsroom in every language it published in, for the prompt and
the map alike.

**Cards for commentary.** A newsroom with both a report and a commentary on a
story received one card keyed by outlet, describing whichever piece carried
framing evidence, so a report's row could wear the reading of the same
newsroom's commentary. Cards are now written per outlet and kind.

## What it does not show

The re-review used drafts written under the old prompts; the writer changes
in the same PR (commentary handling, coverage list) were not in them. Whether
the approve rate on fresh syntheses lands higher is measured after
deployment: the number to watch is raised stories per day against 98 %. The
grounding rule trades one failure for another that is easier to see: a model
that stops quoting sentences would approve everything, and the share of blocks
demoted to notes is worth logging.

## Reproducing it

The bucket counts are a query over `synthesis_review` joined to `synthesis`
on a synced copy, with the keyword patterns quoted above. The re-review is
`triage.build_input` on the newest released drafts of 25 stories followed by
one `ReviewVerdict` call each and `verdict.grounded(...)`; about $0.06 per
run. Scripts were run ad hoc from the session and are not kept.
