# Where the model spend goes, and what a re-write costs

Date: 2026-09-15. Read from the `llm_call` ledger on production, 14 days
(2026-09-01 to 2026-09-15), all prices as the ledger computed them from
DeepSeek's tariff.

## Spend by purpose, last 7 days

| Purpose | Calls | USD | Share of calls in peak hours |
| --- | --- | --- | --- |
| synthesize | 9 896 | 26.72 | 19 % |
| perspective | 53 410 | 18.07 | 19 % |
| review | 2 855 | 5.86 | 19 % |
| extract | 2 715 | 2.51 | 17 % |
| framing_extract | 2 729 | 2.31 | 16 % |
| synthesize_retry | 1 150 | 1.92 | 20 % |
| translate_headline, classify, slug | 2 475 | 0.23 | |
| **total** | | **57.6** | |

Fourteen days: $79.85, $5.70 a day. Writing, cards and review are 87 % of it.

## What was wasted

- Stories later merged as duplicates: $9.20 over 14 days, 12 %. Structural
  cause fixed by decision 0011; expected to fade.
- Candidates that never passed the gate: $0.14. Not worth a rule.
- Synthesis rows that never became a release: 1 817 of 11 444 (16 %) --
  drafts in flight, rejected versions, and versions superseded by the next
  re-write before anyone saw them.

## Re-writes

| | |
| --- | --- |
| stories synthesised in 14 days | 489 |
| DE versions written | 3 817 (7.8 per story; mean 19 counting all statuses) |
| largest version count for one story | 55 |
| re-writes (a version with a predecessor) | 3 328 |
| of which within 6 h of the predecessor | 2 325 |
| of which within 12 h | 2 683 |
| median gap between versions | 4.0 h |
| cost per story version, three languages with cards and review | $0.019 |

The cooldown was three hours and any new article extraction re-armed it, so
a story in the news gained a version roughly every four hours all day. At
$0.019 a version, the 2 325 quick re-writes were about $44 of the fortnight's
$80.

Cards were 53 410 of the week's 71 000 calls and were written afresh on every
version, although a version typically adds one outlet's article and leaves
the other cards' inputs untouched. Their prompt tokens were 72 % cached, but
the output is paid in full every time.

## Peak hours

19 % of calls fell in DeepSeek's peak windows (weekdays 01-04 and 06-10 UTC)
and cost 24 % of the synthesis spend: $14.5 of the week's $57.6 was billed
at the double rate. Moving all of it off-peak would save about $7 a week,
12-13 % of the bill. Peak covers 08:00-12:00 Swiss time on weekdays, the
morning news window, so a first synthesis cannot wait; a re-write of a story
that already has a release can.

## What changed (work package 4 of PR #23)

- `resynthesis_cooldown_hours` 3 -> 6. A first synthesis is never delayed.
- A re-write of a released story is skipped during peak hours
  (`selection.waits_for_off_peak`, `pricing.peak_tariff`); it runs at the
  next off-peak tick.
- A perspective card whose prompt is byte-identical to the previous version's
  (same outlet, kind and framing evidence, recorded as `input_digest` on the
  card) is copied instead of asked again; `perspectives_reused` counts them.

Expected: versions per story per day roughly halved, card calls per re-write
down to the outlets whose article changed, and the peak share of spend near
the share of first syntheses. Read the same three ledger queries after a week.
