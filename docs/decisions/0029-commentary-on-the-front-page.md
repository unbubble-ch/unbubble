# 0029 — Stories with commentary say so on the card, and rank higher within their row

Date: 2026-10-03
Status: accepted, the owner's decision of 2026-10-03. The weight and the
excluded rows were chosen by measurement, below.

Keeps the three principles of [0009](0009-front-page-selection.md). Reads
the commentary that [0025](0025-placing-by-kind.md) and
[0027](0027-one-story-per-occurrence.md) place under «Zum Thema».

## Context

Commentary, analysis and interviews on a story are linked under «Zum Thema»
on the story page. These pieces are where newsrooms argue about an event, and
that comparison is what unbubble exists to show. The front page did not say
which stories had them. On the production page of 2026-10-03, 12 of 33 cards
did.

## Decision

### 1. The card says how many

- **The count.** `StoryCard.commentary_count` and `StorySummary.commentary_count`
  hold the number of pieces the story page lists under «Zum Thema». They are
  counted from the same list the page renders, `queries.released_sources`.
  That list holds the commentary rows of the public release whose article
  `sources.is_confirmed_commentary` accepts: a perspective, or a report that
  check B placed as commentary. A discard is never counted.
- **The rule is applied when the page is read, too.** The release snapshot
  already applies it when the release is written. An article's kind can be
  read again after that, and a piece now classed as discard leaves the page,
  the count and the coverage picture at once, without waiting for a new
  release.
- **Reporting members are not counted.** A founding perspective is coverage,
  and it is counted in `newsroom_count`.
- **The label.** Plain text in the card's meta row, after the newsroom count,
  at the same size but in the body-text ink rather than the meta row's grey:
  «11 Redaktionen · 3 Einordnungen». The wording is «Einordnung(en)» in
  German, «éclairage(s)» in French and «approfondimento/i» in Italian. There
  is no icon and no colour, and nothing is shown when the count is zero. The
  owner chose ink from three rendered variants on 2026-10-03: the meta grey
  (too quiet to notice while scrolling), ink, and a marker-yellow underline.
  The underline was rejected because marker yellow means "something is
  missing" on this site (decisions of 2026-08-28), and the one accent should
  not also mean that something is there.

### 2. Within a row, these stories rank somewhat higher

- **The rule.** In the rows listed below, a story with at least one piece
  under «Zum Thema» has its fit multiplied by `1 + frontpage_commentary_lift`
  for the row's order. The setting is 0.15.
- **It changes only the order.** The lift is the last pass,
  `distribution.lift`, after placement, the blind-spot floors and the capacity
  fill. It cannot change which stories reach the page (relevance and balance)
  or which row a story is in (fit). A zero fit stays zero, so no story enters
  a row it does not belong to. `Placement.score` keeps the unlifted fit. The
  lift can change which stories of a row appear before its display cap,
  because the cap shows the head of the row.
- **Presence, not count.** The number of pieces grows with the size of the
  story, and size is already in `reach` and in the fit of `top`.
- **A factor, not an addend.** The rows score on different scales. A fixed
  addend would weigh more in the rows whose scores are narrow.
- **The lead is not lifted.** It is not a row. It stays the most relevant
  story of the last 24 hours.

### Rows

| row | lifted | why |
|---|---|---|
| `top` | yes | |
| `for_the_left`, `for_the_right` | yes | Lifting changes the order only. Every story in the row is still a blind spot. |
| `all_three_languages` | yes | |
| `unique_perspective`, `opinions` | yes, no effect | Any commentary breaks a single voice. Debates carry no commentary links. |
| `region_de`, `region_fr`, `region_it` | **no** | The row ranks by the region's share of the coverage, which is how it shows what one region reads and the others do not. Lifted at 0.167, Russia's move against Nestlé (6 of its 7 newsrooms German-language) passed six stories that only German-language newsrooms carried. |
| `latest` | **no** | «Neueste» is newest first. |

The flag is `SectionSpec.lifted`. The methodology API serves
`commentary_lift` and `lifted_sections`.

## Measurement

Production was copied on 2026-10-03 at 14:24 UTC: 127 published stories,
article text excluded. The API's own `assemble` was run with the lift at 0
and at each candidate weight. Two measurements:

- **The current page:** 33 cards (the lead and 32 in rows), 12 of them with
  commentary.
- **A replay:** every two hours from 2026-10-02 12:00 to 2026-10-03 14:00
  UTC, 14 pages and 444 cards, 172 of them with commentary. Each story was
  read from the release it had public at that hour. Stories merged or
  retracted since were left out, so the replayed pages are close to what was
  served but not identical.

"Swapped pairs" counts pairs of cards in one row whose order is reversed.
"New cards" counts cards that came into view in front of a row's display cap
and pushed another card behind it. In the final rule, regions and `latest`
are not lifted.

| lift | current page: cards moved | replay: swapped pairs | replay: cards moved up (positions) | replay: new cards | replay: pages changed |
|---:|---:|---:|---:|---:|---:|
| 0.05 | 0 | 10 | 10 (10) | 3 | 7 of 14 |
| 0.10 | 0 | 29 | 21 (29) | 4 | 10 of 14 |
| **0.15** | **0** | **31** | **24 (32)** | **6** | **13 of 14** |
| 0.20 | 0 | 32 | 25 (33) | 6 | 13 of 14 |
| 0.30 | 0 | 34 | 30 (38) | 10 | 13 of 14 |
| 0.50 | 2 | 62 | 43 (66) | 10 | 14 of 14 |

- **What 0.15 does.** About two swaps per page, mostly in `top` (26 of the
  31 pairs) and `all_three_languages` (4). One swap in `for_the_left`, whose
  membership did not change. A card that moves up rises 1.3 positions on
  average. Six cards in 14 pages came into view.
- **Why 0.15.** From 0.10 to 0.20 the effect barely changes (29 to 32 swapped
  pairs, 4 to 6 new cards). In that range the lift settles near-ties and
  nothing more. From 0.30 it starts to overturn real differences: 10 new
  cards, and at 0.50 the swaps double (62) and a fifth of all cards change
  position. 0.15 sits in the middle of
  the flat stretch.
- **In `top` terms,** a story with commentary passes one whose fit is less
  than 15 % higher. At a typical fit of about 0.8, that is about two
  newsrooms of reach (each newsroom adds 0.0625 to the fit, up to eight).
- **On the current page it moves nothing.** The stories with commentary
  already lead their rows. The closest pair in a lifted row needed 0.38.
- **«Neueste»** stayed newest first on all 14 replayed pages. Blind spots
  stayed blind spots by construction, because the lift reorders a row and
  never adds a story to it.

## Consequences

- The card count and the story page cannot disagree: both read one function.
- Setting `UNBUBBLE_FRONTPAGE_COMMENTARY_LIFT=0` switches the lift off. A
  negative value fails at startup.
- The replay covers only 26 hours after the alpha reset. The weight should
  be checked again once a week of pages exists.
