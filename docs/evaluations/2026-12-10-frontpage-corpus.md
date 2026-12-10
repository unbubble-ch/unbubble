# Front-page cost against corpus size — 10 December 2026

## What it settled

The front page loaded every published story, with every article of its
release, on every request. That was 206 ms at 96 stories on 2 October and 13.8 s
and 704 MB at 3,295 on 10 December, when the API reached its 1 GiB limit and
the site stopped answering. Summaries are now built once per story and kept
between requests (`unbubble_api.corpus`); a request rebuilds only the stories
whose release, story row or articles changed. The page it serves is the same
document.

Bounding the corpus by age instead was looked at and left alone. Blind spots
and debates are exempt from the 72-hour window on purpose, and the page really
does draw on them at any age: on the day measured it showed blind-spot stories
38 to 52 days old and a debate 74 days old, and the corpus held four candidates
for one blind-spot section, none younger than 21 days. An age limit would have
changed what the page shows; that is a product decision, not a fix.

## Method

Production on 2026-12-10, about 13:00 UTC: 3,290 published stories whose
releases hold 23,606 sources over 22,031 articles; the articles' stored
analysis is 76 MB compressed. One front-page build was profiled in a one-off
container on the production host, reading only.

For the comparison, production's tables were copied into a local database at
13:58 UTC, without the rows of `synthesis`, `pair_score`, `synthesis_review`,
`llm_call`, `article_content` and `directed_score`, and with the released
syntheses' headline and sections only: 3,295 published stories, 87,047
articles. `main` at be1d0b6 and the change ran against that copy as plain
Python processes calling `get_front_page` and `get_balance_report` for the
three languages, twice over, with the clock fixed at 13:00 UTC so the two runs
rank at the same instant. Peak memory is the process's `ru_maxrss`.

## Results

Where one production build spent 18.8 s (under the profiler):

| part | time |
|---|---|
| loading stories, releases, sources and articles | 11.4 s |
| — of which waiting on the database | 5.0 s |
| — of which decoding the articles' JSON columns | 3.4 s |
| building 3,290 summaries | 5.7 s |
| — of which 16,899 `OutletRead` objects for about 30 outlets | 3.7 s |
| headlines, subjects, selection and placement | about 1.7 s |

Before and after, on the local copy:

| | before | after |
|---|---|---|
| `/v1/frontpage`, each language | 13.4–14.0 s | 0.38–0.56 s |
| `/v1/frontpage/balance`, each language | 13.7–14.2 s | 0.53–0.79 s |
| first front page after a start | 13.9 s | 14.3 s |
| peak memory over the twelve requests | 704 MB | 156 MB |
| response bodies, six documents | | byte-identical |

What stays proportional to the corpus after the change:

| | at 3,295 stories |
|---|---|
| the stamp query that finds changed stories | 180 ms median of 20, 494 ms worst |
| kept summaries | 26.8 MB, 8.3 KB a story |
| resident memory once built | 144 MB |

At about 40 stories a day the kept summaries grow by roughly 120 MB a year.

Production that day, for the record: the API process was 1.0 GiB resident with
470 MB in swap, `/ready` did not answer within 60 s, and the container had
been up for 48 days without a restart, because a process at its memory limit
with swap available is throttled rather than killed. After a restart, three
passes over the endpoints took it from 230 to 621 MiB, and it was back at the
limit 25 minutes later. The web container asks for the front page and the
balance report in three languages, so several 700 MB builds overlap.

## What it does not show

- One corpus, one day. The identical output is for that clock time and that
  data; it shows the selection is unchanged, not that every invalidation path
  is right. Those are covered by `services/api/tests/test_corpus.py`.
- Times are from a laptop, sequential, with no other load. Production's own
  figure for the old code was 16 to 33 s a request.
- The first build after a start still costs what every request used to. The
  release warms the three front pages before it finishes
  (`deploy/scripts/warm-web-cache.mjs`), so a reader should not be the one
  to pay it; that was not measured here.
- Kept summaries rely on `updated_at` moving when a story or article row
  changes. The ORM and Core updates in the pipeline do that; raw SQL does
  not, and the only raw updates today are in migrations, which restart the
  process.

## Reproducing it

Copy production with `make sync-prod-db` (the partial copy used here was made
by hand with `pg_dump --exclude-table-data`). Check out be1d0b6 and the change
side by side, and for each run a script that calls
`unbubble_api.routers.home.get_front_page` and
`unbubble_api.routers.balance.get_balance_report` for every `Language` with
`datetime` in both modules replaced by a class whose `now()` is fixed, writing
`model_dump(mode="json")` to a file. `diff -r` the two directories.
