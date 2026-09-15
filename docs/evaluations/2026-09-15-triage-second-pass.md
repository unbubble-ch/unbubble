# The grounded reviewer's first day, and the second pass over its raises

Date: 2026-09-15, evening. Follows
[the morning's measurement](2026-09-15-triage-raise-rate.md), whose fixes went
live at 14:12 the same day.

## What the first day showed

The first synthesis run at the new prompt version triaged 32 stories: 3
approved, 29 raised. Every block now carried the sentence it objected to, so
the blocks could be read one by one. Of the 56 blocks in the German versions:

| Kind | Blocks | Stories | Whose fault |
| --- | --- | --- | --- |
| perspective card contradicts the source extract | 31 | 11 | writer (cards) |
| coverage sentence matches the list, blocked for its wording | 12 | 10 | reviewer |
| claim over all texts refuted by one extract («in keiner der acht Redaktionen …») | 7 | 4 | writer (insight) |
| other | 6 | 5 | mixed |

The reviewer's own pattern had changed shape rather than gone: instead of
misreading the list it now conceded the sentence was right -- «die
Abdeckungsliste nennt dort tatsächlich keine Redaktion» -- and blocked it for
what it «suggeriert», or for the word «nur».

## The second pass

Same 40 drafts (the day's triaged stories, three languages each), re-reviewed
with the prompt of work package 2, which says in so many words that a
coverage sentence is checked against the list and nothing else, gives the
day's own examples, and forbids an entry that first concedes and then
objects. The model, temperature and grounding rule were unchanged.

| | Stories |
| --- | --- |
| raised by the deployed reviewer | 36 of 40 |
| raised by the re-review | 29 of 40 (one review returned invalid JSON twice) |

123 blocks remained, 31 of them about coverage. Read in full, the 31 split
into three groups:

1. **Genuine writer errors**, which the reviewer is right to block: the German
   version counts seven Deutschschweiz newsrooms where the list has eight;
   «acht Redaktionen» where the list has nine; «fünf Berichte» for six
   extracts; «nur ein Kommentar aus der Romandie» beside three newsrooms;
   RTS and Watson named under the wrong mastheads. Counting is where the
   writer goes wrong, so the writer prompt now says: do not count, name.
2. **The reviewer disagreeing with the writer's permitted wording.** «Dünn»
   for a region with two newsrooms is what the writer is told to write; the
   reviewer blocked it four times as an «Abwertung». And statements about
   measured positions («keine links eingestufte Redaktion im Material») were
   blocked because «die Abdeckungsliste enthält keine politische
   Einordnung» -- true, the list does not; the extract headers do, and the
   prompt now points there (and prints «nicht eingestuft» instead of `None`).
3. **The reviewer cancelling itself mid-sentence**: «kein Eintrag», «kein
   blockierendes Problem», «darf nicht beanstandet werden», «widerspricht der
   Liste nicht». Eight blocks, none a problem, several continuing with the
   connotation. The closing-clause sanitiser missed them because the
   concession sat mid-text. Those four phrases now cancel an entry wherever
   they stand; «ist korrekt» and «zulässig» mid-text stay with the
   closing-clause rule, because «das ist zulässig. Allerdings fehlt die
   Perspektive zu RTS» is a real finding (seen the same morning).

The remaining 92 blocks are mostly perspective cards contradicting the
extract they were written from, and insight sentences refuted by one extract.
Those are the writer's, and a second review does not fix them; a revision
that sees the reviewer's sentence does (work package 3).

## Numbers to read after the deploy

The raise rate at the next prompt version, split by whose fault the surviving
blocks are, on the first 40 stories. The reviewer's share should be near zero;
what remains is the writer's, and the measure of the revision loop.
