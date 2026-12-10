# Why old stories were chosen over new ones — 10 December 2026

## What it settled

The front page showed blind spots six to seven weeks old while 24 from that
week qualified for the same row. The cause was not the missing age limit but
where the exemption from the 72-hour window was applied: before the
round-robin, so that a coverage class with no news filled its turn from the
archive. Old stories now enter only to fill a scarce row short of its floor
(decision 0037).

## Method

The local copy of production used for the two evaluations of the same day:
3,300 published stories, clock fixed at 2026-12-10 13:00 UTC. Three versions
of the page were built with the same harness (`get_front_page` and
`get_balance_report`, three languages): `main` at 466efc7 with no limit, the
30-day limit of decision 0036, and this change on top of it.

For the trace, one build on `main` was taken apart: every story in the
selected pool with its age, balance class, relevance terms and section fits,
and where it was seated; and the same for every story up to seven days old
that qualified for «the left is not covering this».

## Results

The selected pool on `main`, 44 stories, by class and age:

| class | up to 3 days | 3 to 30 days | over 30 days | in the corpus: up to 3 days / older |
|---|---|---|---|---|
| all sides | 9 | 0 | 0 | 19 / 294 |
| centre only | 8 | 0 | 0 | 50 / 700 |
| left and centre | 8 | 0 | 3 | 8 / 143 |
| right and centre | 8 | 0 | 0 | 74 / 1,976 |
| right only | 0 | 1 | 7 | 0 / 37 |

The eight right-only stories: 13.1, 36.9, 37.1, 37.9, 42.8, 51.9, 53.9 and
69.1 days old, every one at relevance 0.77 (recency 0.00, quality 0.81, reach
0.25). Three were seated in «the left is not covering this», two in the
Italian-region row, one in the German-region row, two past a row's cap.

Stories up to seven days old that qualified for that row: 24, all in the
right-and-centre class, none in the pool. The eight most relevant scored 1.13
to 1.70, with a fit for the row of 0.52 to 0.76, against 0.80 to 1.00 for the
right-only stories that held it.

The German page in the three versions, ages in days:

| section | no limit | 30-day limit | old stories through floors |
|---|---|---|---|
| top | 0, 1, 2, 1, 1, 0 | 0, 1, 2, 1, 1, 0 | 0, 1, 2, 2, 0, 1 |
| the left is not covering | 43, 38, 52 | 10, 11, 29 | 1, 1 |
| the right is not covering | 41, 49 | 22 | 22 |
| single voices | none | none | none |
| opinions compared | 74 | 6 | 1, 2 |
| all three languages | 1, 1, 2 | 1, 1, 0 | 1, 1, 1 |
| German-speaking region | 0, 13 | 0, 22 | 0, 1 |
| French-speaking region | 0, 1 | 0, 1 | 1, 1 |
| Italian-speaking region | 37, 37 | 0, 2 | 0, 2 |
| latest, 12 stories | 0 to 2 | 0 to 2 | 0 to 1 |
| stories in sections | 33 | 32 | 32 |
| of them older than 3 days | 9 | 6 | 1 |

Lead and subject rows are the same in all three. The French and Italian pages
select the same stories as the German one in each version.

What the page shows, by side (lead and sections, from the balance report):

| | no limit | 30-day limit | through floors |
|---|---|---|---|
| stories | 34 | 33 | 33 |
| with left coverage | 13 | 14 | 9 |
| with right coverage | 18 | 16 | 18 |
| left but not right | 8 | 9 | 5 |
| right but not left | 13 | 11 | 14 |
| both | 5 | 5 | 4 |
| neither | 8 | 8 | 10 |
| newsrooms | 14 | 14 | 13 |

Stories per outlet on the page, left-rated: Le Courrier 12, 13, 9; WOZ 5, 3,
3; P.S. Zeitung 1, 1, 0; Republik 1, 1, 1. Right-rated: NZZ 16, 14, 11;
Corriere del Ticino 12, 8, 12; Weltwoche 5, 6, 3.

A first version of the change left «the left is not covering this» empty.
Two stories in the pool qualified for it, so its floor of two read as met,
and both were shown in a subject's row. The floor now counts only stories
that can still be seated.

## What it does not show

- One day. The right-only class having no fresh story is what made that day
  an extreme case; how often it happens was not counted.
- Whether readers are better served by the fresher page or by the one with
  more left coverage on it. The side counts above are the cost, stated; the
  measurement does not weigh it.
- The blind-spot row shows two stories where three would fit, because the
  floor is two. Nothing here says which is right.

## Reproducing it

As in [the corpus evaluation](2026-12-10-frontpage-corpus.md). For the trace,
call `unbubble_api.routers.home.assemble` with the clock fixed and print, for
each story of `built.pool`, `balance_class`, `relevance`, `fits` and the
section it was served in.
