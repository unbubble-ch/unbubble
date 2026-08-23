# 0009 — Front-page selection, balance and placement

Date: 2026-08-23
Status: accepted

## Context

The front page filled a fixed set of named slots in priority order, each section
claiming what earlier ones had not taken. That failed in both directions at
once. On a small corpus the later sections came back empty, because the specific
ones consumed everything. And because "facet" sections deduped only within
themselves, one story appeared three times: 21 slots holding 13 distinct
stories, with the lead reappearing under both *Neueste* and *Alle drei
Sprachen*. A reader scrolling past the same headline three times does not read it
as a thorough facet. They read it as a page that cannot count.

A second problem was structural rather than cosmetic, and it is the one that
actually matters for this product. **Publication volume was about to become
editorial weighting.** The Weltwoche publishes on all seven weekdays and the WOZ
on one. Any ranking by merit alone therefore fills the page with right-only
stories — not because they matter more, but because there are more of them. A
site whose entire premise is that media coverage is unevenly distributed cannot
let the highest-volume outlet set its own agenda by volume.

## Decision

Three separable decisions, deliberately kept apart so each is inspectable.

### 1. Relevance decides merit

`recency × prestige × reach`, weights in config:

* **Recency** decays exponentially, 36-hour half-life. Decay rather than a
  cut-off, so the page changes hourly without discarding a strong story the
  moment a weaker newer one arrives.
* **Prestige** is the **maximum** quality score among covering outlets, never
  the mean. One deeply reported piece is what makes a story worth a reader's
  click, and averaging lets a swarm of commodity coverage drag down a story the
  NZZ also carried. Normalised per study, so 5.5/10 outranks 50/100. An outlet
  no study rated counts **neutral, not zero** — otherwise the public
  broadcasters are pushed off the page on a number nobody published about them.
* **Reach** saturates at eight newsrooms. One against four is niche against
  national; eight against eleven is noise.

### 2. Balance decides entry

Stories reach the page by round-robin across four classes — `left_only`,
`right_only`, `mixed`, `unrated` — taking the most relevant unpicked story from
each in turn. Volume decides *which* right-only story appears, never *how many*
do. A class that runs dry donates its slots rather than holding them empty:
balance is a target, not a quota enforced against reality.

The page prints its own balance counts. That claim is worth more as a number a
reader can check than as a paragraph on the methodology page.

### 3. Fit decides placement

A score per `(story, section)` pair where **zero is a hard exclusion, not a low
score**. A story the left *did* cover can never appear under "the left is not
covering this", however empty that section is: a section heading is a claim
about its contents, and an empty section is a smaller failure than a false one.

Placement is **best-fit then rebalance**. Everyone goes to their
highest-scoring section; then, while any section holds at least two more stories
than another, the story that *loses the least* fit moves across. Each move
strictly reduces the gap, so it terminates.

Keeping entry and placement separate is what lets a one-sided story with modest
reach hold its blind-spot slot: it competes for *entry* against other one-sided
stories, not against the day's biggest event.

## Alternatives rejected

Both looked correct, and each failed a test written before it.

**Protected sections drained first.** The product's own sections — blind spots,
widest measured gap — are rare by construction, so the first design ran them to
exhaustion before the generic ones. With twelve stories that all fitted
everywhere, that put six in each of two sections and left the rest empty.
Protection had become priority again in a new costume.

**Least-loaded section first, taking its best remaining story.** Balances
beautifully and places badly. A rare section, being empty, gets first pick and
takes a story that fitted a later section far better: measured on a case with
one story at 0.95 for *top* and 0.3 for a blind spot, it went to the blind spot
— total fit 0.5, against 1.15 for the other assignment.

A third bug came from the fix itself. The rebalance loop edited its own
`sections` argument to skip sections it could not fill, which also changed the
tie-break ordering used earlier in the same function, so the output depended on
how many rounds had run. It tracks a `stuck` set instead.

## Consequences

* Sections are unbounded and capped at display time (12), so ten sections put at
  most ~120 stories on the page. Every row states how many it left out: a capped
  row that looks complete is a quiet lie about how much coverage exists.
* Facets are now entry points rather than exhaustive lists. *Alle drei Sprachen*
  no longer shows every trilingual story, only those no more specific section
  claimed. Recorded rather than hidden, because it is a real loss.
* `HomePage` is a uniform list of sections. The old shape — one field per
  section in three different types — forced the frontend to know every section by
  name and made "add a section" a change in three files.
* Ties break on the caller's ordering and then the id, never on dictionary
  iteration order. Otherwise the page reshuffles between identical requests and
  nothing about it is reproducible.
* On the current corpus `for_the_right`, `breaking` and `latest` come back empty.
  That is 13 published stories against 203 candidates — human review throughput,
  not the algorithm — and it resolves as the queue is worked through.
