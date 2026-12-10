# An age limit for the scarce front-page sections — 10 December 2026

## What it settled

Blind spots, single voices and debates leave the front page 30 days after they
were last covered (decision 0036). On the day measured that removed every
story older than 30 days from the page and cost it one slot. The API holds
about half the corpus instead of all of it. Requests are not noticeably
faster; that was already settled by keeping the summaries
([evaluation](2026-12-10-frontpage-corpus.md)).

## Method

The same local copy of production as the evaluation above, by now 3,300
published stories, and the same harness: `get_front_page` and
`get_balance_report` for three languages with the clock fixed at 2026-12-10
13:00 UTC. Before is `main` at 466efc7; after is the change with the default
of 30 days. Ages are days since `active_at`.

The candidates per limit were counted on production the same day over 3,290
published stories, with the fit rules the page itself uses.

To check that asking the database for less changes nothing, the change was run
a third time with the bound switched off, so that every published story was
read and only the rule in `within_reach` applied.

## Results

The German front page, by section (the French and Italian pages select the
same stories):

| section | ages before | ages after |
|---|---|---|
| top | 0, 1, 2, 1, 1, 0 | unchanged |
| for the left (the left is not covering) | 43, 38, 52 | 10, 11, 29 |
| for the right (the right is not covering) | 41, 49 | 22 |
| single voices | none | none |
| opinions compared | 74 | 6 |
| all three languages | 1, 1, 2 | 1, 1, 0 |
| German-speaking region | 0, 13 | 0, 22 |
| French-speaking region | 0, 1 | unchanged |
| Italian-speaking region | 37, 37 | 0, 2 |
| latest | 12 stories, 0 to 2 days | 12 stories, 0 to 2 days, 9 the same |

Lead and subject rows are unchanged. Stories in sections: 33 before, 32
after. Balance classes: `left_lean` 11 to 10, the others unchanged.

Candidates inside each limit:

| limit | published stories | left blind spot | right blind spot | debates |
|---|---|---|---|---|
| 7 days | 296 | 23 | 0 | 12 |
| 14 days | 606 | 52 | 0 | 27 |
| 21 days | 893 | 89 | 0 | 35 |
| 30 days | 1,353 | 153 | 1 | 56 |
| none | 3,290 | 411 | 4 | 157 |

What the API holds and does:

| | every published story | within the limit |
|---|---|---|
| stories held | 3,300 | 1,680 |
| kept summaries | 26.8 MB | 15.2 MB |
| finding changed stories, median of 7 | 134 ms | 110 ms |
| first front page after a start | 13.3 s | 7.2 s |
| peak memory over twelve requests | 156 MB | 139 MB |
| a front page once built | 0.29–0.46 s | 0.29–0.46 s |

The 1,680 are the stories released or first published in the last 32 days
(the limit plus two days of slack, below) and 590 earlier steps of their
subjects.

With the database bound switched off, the six response bodies are
byte-identical to those with it on.

The bound rests on a release being newer than every article in it. Of 3,300
releases, 20 hold an article dated after the release, none by as much as a
day; the query asks two days further back than the limit.

A first version put the subject steps into the stamp query as a subquery. The
planner estimated 11 rows for it, found 590 and compared 1.2 million row pairs
on the way: 152 ms, slower than reading everything. Asked as its own query it
is the 110 ms above.

## What it does not show

- One day's page. How often the right-blind-spot column is empty under the
  limit is inferred from four candidates in 83 days, not observed.
- Whether 30 is the right number for readers. It is the smallest round limit
  that keeps debates and leaves the rarer blind spot a chance; nothing here
  measures what a reader makes of a 29-day-old story.
- The time to find changed stories still includes two scans that grow with
  the corpus (`story` and `story_release`, about 10 ms together here).

## Reproducing it

As in the evaluation above, with `main` at 466efc7 as the baseline. For the
third run, replace `unbubble_api.corpus._stamps` with a wrapper that passes
`since=None`.
