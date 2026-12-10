# 0037 — An old story reaches the front page only to fill its own row

Date: 2026-12-10
Status: accepted, the owner's. Replaces the exemption from the
72-hour window (2026-09-10, docs/product.md 8.2b). Decision 0036's 30-day limit
stays as the outer bound.

## Context

Blind spots, single voices and debates were exempt from the 72-hour window, so
that their rows would not stand empty between the weekly titles' issues. The
exemption was applied before selection, which put those stories into the
round-robin that fills the page class by class.

Traced on a copy of production, 2026-12-10, 3,300 published stories
([evaluation](../evaluations/2026-12-10-frontpage-old-stories.md)):

- The round-robin gives each coverage class a turn. The right-only class had
  no story from the last three days and 37 older ones, all exempt. It took
  eight of 44 places, with stories 13 to 69 days old.
- Those eight scored 0.77 each: recency zero, the same outlet quality, the
  same reach. Which of the 37 appeared was decided by the daily jitter.
- 24 stories from the last seven days qualified for «the left is not covering
  this», at relevance 1.1 to 1.7. They sit in the right-and-centre class,
  which had 74 fresh stories competing for eight turns; none of the eight
  that won qualified for the row.
- The row holds three. Of the other five old stories, two were seated in the
  Italian-region row and one in the German-region row.

Decision 0036 shortened this to 30 days and left the mechanism in place: the
row then showed stories 10, 11 and 29 days old.

## Decision

1. **The 72-hour window applies to every story.** Nothing older takes part in
   the selection (`fresh_pool`).
2. **A scarce row short of its floor is topped up** (`floor_shortfall`): first
   from the fresh candidates, then from everything within decision 0036's
   limit, most relevant first. So this week's blind spot is taken before last
   month's, and last month's rather than an empty row.
3. **Single voices and debates get a floor of two**, like the blind spots.
   The floor is now the only way past the window, and both pools refill more
   slowly than daily: a debate is dated by its first piece and is up to two
   weeks old the day it forms (decision 0012).
4. **A floor counts what can be seated.** The lead and the stories in a
   subject's row qualify for a section without filling it. Counting them left
   the blind-spot row empty with its floor "met" by two stories that were both
   in a subject's row, which the first version of this change ran into.

## Consequences

Measured on the same copy, German page (the French and Italian pages select
the same stories):

- Stories older than three days in the sections: 9 before, 6 with decision
  0036 alone, 1 with this. The one is the only right blind spot within 30
  days.
- «The left is not covering this» shows two stories, both a day old (before:
  43, 38 and 52 days). The floor is two and the row holds three; it shows a
  third only when the selection itself brought one.
- The debates row shows two, 1 and 2 days old (before: one, 74 days).
- No old story is seated in a regional row.

**The page carries fewer stories with left coverage**, and this is the cost to
weigh. Counted over the lead and the sections:

| | no limit | decision 0036 | this |
|---|---|---|---|
| stories with left coverage | 13 | 14 | 9 |
| stories with right coverage | 18 | 16 | 18 |
| left but not right | 8 | 9 | 5 |
| right but not left | 13 | 11 | 14 |
| newsrooms on the page | 14 | 14 | 13 |

The older stories were where much of the left coverage came from: Le Courrier
goes from 12 stories to 9, the WOZ from 5 to 3, and the P.S. Zeitung's one
story leaves the page. In the three days measured, eight stories were covered
by the left and the centre but not the right, against 74 by the right and the
centre but not the left. The page showed more balance than that week's
coverage had by reaching back for it. Whether a front page should do that is
the question this decision answers with no; if the answer is yes, the place to
do it is a stated rule about balance, not an exemption about age.

Not done: raising the blind-spot rows' floor to their cap of three, so that
the row fills whenever three qualify. It would change what the methodology
page states («mindestens 2 Storys pro blindem Fleck») and is a separate
question.
