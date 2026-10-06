# 0034 — A subject is anchored on any of its steps that reached the page

Date: 2026-10-06
Status: accepted, the owner's, 2026-10-06. Supersedes the clause of
[0032](0032-evolving-subjects.md) that a row is formed only from stories that
reached the page on their own ("Which stories reach the page does not
change").

## Context

The owner, a day after the band went live: "the bundled stories from
yesterday are no longer visible today, even though I guess they still have
relevance as it dominated the news for days."

Under 0032 a subject got a row only when two of its stories each won a place
in the balanced selection. A subject's steps therefore competed against
each other for the same slots. On production at 2026-10-06 18:28 UTC:

| Subject | Steps in the 72-hour pool | Of those on the page |
| --- | --- | --- |
| Parmelins Rücktritt und Nachfolge | 6 (10 published) | 1 |
| Gruppenvergewaltigung an der Cornell University | 4 | 1 |
| Spanien vor Neuwahlen | 3 | 1 |
| Pestverdacht bei Irkutsk | 3 | 1 |
| Schülerproteste in Frankreich | 4 | 2 |

Only the school protests got a row. The Parmelin succession, with a new step
four hours old, showed as a single card.

## Decision

- **Any step on the page anchors its subject.** When one of a subject's
  stories reaches the page through the ordinary selection, the subject gets
  a row (the lead aside, which never anchors one and never appears in one).
- **The row shows the subject's latest steps**, up to six, whether or not
  those won a place of their own, older than 72 hours included. They are
  the context of the step that did.
- **A subject stays as long as new steps keep coming,** and leaves with its
  last step once nothing new has reached the page.
- **Which stories the selection puts on the page is unchanged.** A row adds
  the earlier steps beside them, and the page's printed balance counts them.
- The cap stays at three rows.

## Measured

The same production state, assembled with this rule (read only):

- Three rows: Schülerproteste in Frankreich (4 of 4 steps), Parmelins
  Rücktritt und Nachfolge (6 of 10, from Dettling's withdrawal to «Rickli
  und Friedli als SVP-Bundesratskandidatinnen im Gespräch»), Spanien vor
  Neuwahlen (3 of 3). Nine subjects had a step on the page; the cap of three
  kept the rows for the most relevant anchors.
- The page shows 47 stories instead of 40. The added seven are earlier
  steps of the three subjects.
- The newest Parmelin step was the lead and so stays out of its row, which
  starts with the step before it.
