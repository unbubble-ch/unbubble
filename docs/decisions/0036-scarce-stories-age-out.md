# 0036 — Blind spots, single voices and debates leave the front page after 30 days

Date: 2026-12-10
Status: accepted, the owner's. Reverses the "no age limit" half of the change
of 2026-09-10 (docs/product.md 8.2b); the exemption from the 72-hour window
stays.

## Context

Since 2026-09-10 a story that feeds a scarce section (a measured blind spot, a
single voice, a debate) is exempt from the 72-hour window, and the blind-spot
floors search every published story. That was measured on a corpus three weeks
old, where "any age" meant "up to three weeks".

Three months on it means something else. On 2026-12-10, over 3,290 published
stories, the page showed blind spots 38, 43 and 52 days old, two more of 41 and
49 days, a debate of 74 days and two Italian-region stories of 37 days, beside
that morning's news and under that day's date
([evaluation](../evaluations/2026-12-10-frontpage-age-limit.md)). Relevance has
no way to prefer a newer one: its recency term has a 36-hour half-life, so a
story of ten days and one of seventy score the same on it and are told apart
only by outlet quality, reach and the day's jitter.

It also meant the API had to know the coverage of every story ever published
to build one page, which is what took the site down that day
([evaluation](../evaluations/2026-12-10-frontpage-corpus.md)).

## Decision

No story reaches the front page more than `frontpage_scarce_max_age_days`
after it was last being covered (`active_at`, decision 0017). The default is
30 days. The limit is applied before anything picks a story, so it binds the
72-hour exemption and the blind-spot floors alike
(`unbubble_core.frontpage.within_reach`).

Two things it does not touch:

- **The floor against an empty page.** With fewer than `frontpage_min_pool`
  stories inside the limit, the newest stories of any age fill the pool, as
  they already do for the 72-hour window.
- **A subject's row.** It shows the subject's latest steps and counts all of
  them, however old the earlier ones are. Only a step inside the limit can
  anchor a row.

Thirty days rather than fewer because of what the sections can draw on:

| limit | left blind spot | right blind spot | debates |
|---|---|---|---|
| 7 days | 23 | 0 | 12 |
| 14 days | 52 | 0 | 27 |
| 21 days | 89 | 0 | 35 |
| 30 days | 153 | 1 | 56 |
| none | 411 | 4 | 157 |

A debate is dated by its first piece and is up to two weeks old by the time
its third newsroom has spoken (decision 0012), so 14 days would retire most
debates the day they form. A right blind spot forms about once in three weeks;
below 30 days that section is empty most of the time.

## Consequences

- The section «the right is not covering this» will often hold one story or
  none. That is the corpus: four such stories in 83 days. A short or empty
  column is the smaller failure than a seven-week-old story under today's
  date.
- On the day measured the page went from 33 stories in sections to 32. Every
  story older than 30 days left; the left blind spots became 10, 11 and 29
  days old, the debate 6 days.
- The API keeps summaries only for stories inside the limit, plus the earlier
  steps of their subjects: 1,680 of 3,300 that day. What it holds and reads
  per request follows the publishing rate, not the age of the site.
- The methodology page states the limit, in all three languages, from the
  running configuration.
