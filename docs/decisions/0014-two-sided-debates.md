# 0014 — Two newsrooms on different measured sides found a debate

Date: 2026-09-16
Status: accepted — owner's request of 2026-09-16 («I would love to always have at least 3 here»), implemented the same day

## Context

Decision 0012 formed a debate story from opinion pieces of at least three
newsrooms on one subject within 14 days, at a subject floor of 0.62. One day
after the classifier had labelled the whole corpus, production held exactly
one debate, and «Meinungen im Vergleich» showed exactly one row.

The front page was not the constraint. Debates are already exempt from the
freshness window like blind spots and single voices, so once they exist they
stay until newer ones push them off the cap of four; no floor could conjure a
second one. Discovery was the constraint. Measured on the production pool on
2026-09-16 (295 unhomed opinion pieces in 14 days, all with vectors;
docs/evaluations/2026-09-16-debate-floor-sweep.md):

| Floor | 3+ newsrooms | 2-newsroom groups held back | of those across two sides or languages |
| --- | --- | --- | --- |
| 0.62 | 0 new | 12 | 11 |
| 0.60 | 0 | | |
| 0.58 | 2 | 23 | 20 |
| 0.56 | 1 | | |

Widening the window to 21 days changed nothing. The two-newsroom groups held
back at the current floor are the section's purpose in miniature: Le Temps
against the Tages-Anzeiger on assisted dying, the WOZ against Blick on health
premiums, the NZZ against the Tages-Anzeiger on teachers' pay, Le Courrier
against Watson on the food initiative, the NZZ against Blick on the German
car industry. Lowering the floor to 0.58 would add two three-newsroom debates,
one of them a loose «party leadership» grab-bag across two countries.

## Decision

1. **Two newsrooms suffice when they stand on different measured sides** of
   the fög scale (left, centre, right). An unrated title is no side: two
   unrated newsrooms, or one rated and one not, still need a third voice. The
   rule is `clustering.debates.across_sides`, switchable by
   `debate_two_sides_suffice`.
2. **The floor stays at 0.62 and the window at 14 days.** The floor was tuned
   against grab-bags on 2026-09-14 and the sweep shows the same trade-off
   today; the count the owner asked for comes from the newsroom rule, not from
   admitting looser subjects.
3. **The section renders as spread rows**, the layout built for the block it
   replaced: full-width rows with the two poles named beside them. The
   carousel fallback put a single fixed-width card on a phone and left the rest
   of the row empty.

## Consequences

- At the current pool this admits about six debates instead of one; sport
  groups stay out through the existing sport filter, digests through the
  digest rule.
- A two-newsroom debate is thinner than a three-newsroom one. The page says
  «2 Redaktionen» on the row, and the story page names both, so the reader is
  not told more than there is.
- The Methodik page states the rule; the API serves the switch.
- To measure after a week: how many debates exist, how many of them two-sided
  pairs, and whether any pair reads as a grab-bag rather than a debate.
