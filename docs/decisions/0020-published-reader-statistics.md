# 0020 — Publish reader statistics on the site, per newsroom, with small counts withheld

Date: 2026-09-29
Status: accepted

## Context

Decision 0019 made the site count what readers do: how far they read, and
which newsroom they click through to. Those numbers had one audience, whoever
logged in to Umami.

Two other audiences need them. A newsroom asks an aggregator one question
first: do you send us readers, or keep them? Foundations that support the
project ask whether it does what it claims. And readers have as much claim to
the answer as the ownership chart on every outlet page already gives them.
This is the transparency the product argues for, applied to itself.

The owner chose between three shapes (2026-09-29):

- **A. One Umami website per outlet**, with every outbound click sent twice,
  and a public Umami link per newsroom. It stays inside Umami, but means about
  forty extra sites, provisioned by a script, and a generic English interface.
- **B. Our own statistics page** fed from the Umami API: trilingual, in the
  site's design, per newsroom on its outlet page, with small counts withheld.
- **Umami alone**: one public board. Umami 3.3.1 boards cannot filter a single
  component (checked in its source: `BoardComponentConfig` has no filter), and
  a share page's filters are URL parameters the viewer can remove, so no
  per-newsroom view is possible.

## Decision

**B**, with a link to one public Umami view for the full overview.

- A daily Dagster asset, `reader_stats`, reads Umami through a view-only
  account and copies aggregate counts into `reader_stats`. It covers the last
  thirty days, replaced daily, and each closed calendar month, written once.
  The page never depends on Umami being up, and a closed month keeps the
  figures it closed with.
- `/statistik` shows the whole site. Each outlet page shows the readers sent
  to that newsroom, from which language region, and where on the story the
  link was.
- **Counts under 10 are withheld**, shown as "< 10" (`MIN_COUNT` in
  `unbubble_core.reader_stats`). Zero is shown, because it identifies nobody.
  When exactly one part of a breakdown is withheld, the smallest other part is
  withheld with it, so the hidden one cannot be recovered by subtraction.
  Ten is a cautious round number, a convention rather than a measurement.
- **Clicks and readers are kept apart.** A click is an opened article; a
  reader is a distinct browser in the period. Umami's event counts give the
  first and its goal report the second. Both were checked against a local
  Umami 3.3.1 seeded with known events: every figure matched, including a
  newsroom with 5 clicks from 4 readers.
- **Nothing reaches back before 2026-09-30**, the first whole day with the
  events of decision 0019 (`COUNTING_SINCE`). Umami counted visitors before
  that but no story opens and no clicks. A thirty-day window reaching further
  back would set visitors from thirty days against clicks from a few. A
  September row would read as a month in which almost nobody went on to a
  newsroom. So the window starts on that day at the earliest, and the page
  says "since" rather than "last 30 days" while it does. The first listed
  month is October 2026, and the first figures appear on the morning of
  2026-10-01.
- The asset is also the **silence alarm**. It writes its figures and then
  fails red if not one page view reached Umami in the previous 24 hours. The
  CSP that blocked the tracker from 2026-09-10 to 2026-09-29 would have shown
  up the next morning.

## Consequences

- The site depends on Umami's HTTP API, not its database: `event-data/values`,
  `stats`, and the `goal` and `funnel` reports. These are documented, and
  tested against the pinned version. An Umami upgrade should re-run the check
  in docs/analytics.md.
- Visitors reset every calendar month (Umami's salt rotation), so a thirty-day
  window that crosses a month boundary can count a returning reader twice.
  The page says visitors are counted per month.
- During the private alpha every figure comes from a handful of testers and
  most are withheld. That is the rule working, not a fault.
