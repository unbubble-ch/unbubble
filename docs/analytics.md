# Reader analytics

What unbubble counts, why, and where to read it. The decision to count events
at all, and its limits, is [decision 0019](decisions/0019-reader-analytics-events.md).
The code is `apps/web/app/composables/useAnalytics.ts`. Its `AnalyticsEvents`
map is the authority on the vocabulary, and this page describes it.

Everything goes to the self-hosted Umami instance on the analytics subdomain,
which the Caddyfile's CSP names in `script-src` and `connect-src`. A test fails
if either loses it.

## Events

| Event | Fires when | Properties |
|---|---|---|
| page view | Umami's own, on every route | path, referrer, browser language, device, country; `utm_source` if present |
| `front-section-seen` | a front-page block first reaches the upper two thirds of the viewport, once per page view | `section`, `rank` (position on the page) |
| `story-open` | a story link inside a front-page block is clicked | `section`, `rank` (the story's position in its block) |
| `story-section-seen` | as for the front page, on a story page | `section`, `rank` |
| `story-engaged` | a story page has been visible for 15 seconds, once per story view | `kind`, `newsrooms`, `age` (bucket) |
| `outbound` | a link to a newsroom's article is clicked (a left or middle click, not a right click) | `outlet`, `outlet_lang`, `article_lang`, `site_lang`, `cross_language`, `zone`, `placement`, `paywalled`, `opinion`, `story` |
| `language-switch` | the reader changes the site language | `from`, `to` |
| `lens-change` | the source list is re-sorted | `lens` |
| `source-filter` | a source filter is touched | `action`, `value` |
| `share` | a story is shared or its link copied | `method` |

Section keys are the `data-section` attributes in `pages/index.vue` and
`pages/story/[slug].vue`. On the front page they are the API's section keys
(`top`, `unique_perspective`, `opinions`, `latest`, …) plus `lead`,
`blind-spots`, `all_three_languages`, `language-borders`, `subjects` (the band of evolving subjects, decision 0032) and `balance`. On a
story page they are `instrument`, `shared-facts`, `insight`, `blind-spots`,
`sources`, `related` (only when the story follows or is followed by another)
and `end`.

`placement` says which outbound link was used. `lead` is the headline of a
newsroom's article in the source list and `more` is one of its further pieces.
`copy` is the same text at another masthead, `rerun` is a republication, and
`photo-credit` is the credit on a preview picture. `insight`, a newsroom named
in «Was auffällt», appears only in data collected before 2026-10-03: since then
those names jump to the newsroom's block on the same page and are not outbound
links ([decision 0030](decisions/0030-one-reading-per-newsroom.md)).

`zone` is `outletZone()` from `shared/domain/spectrum.ts`, the same function
the spectrum uses, so a click is counted on the side the reader saw. It is
never shown to readers.

Links shared through the Share button carry `?utm_source=share`, so Umami's UTM
report shows the visits that word of mouth brings back. The canonical link
ignores the query.

## Conventions, not measurements

- **15 seconds** for `story-engaged` is roughly one reading of the shared-facts
  paragraph. It is a convention chosen to separate reading from bouncing, not a
  measured threshold. Treat it as an indicator and do not compare it with other
  sites' "engaged" figures.
- **The upper two thirds** for section-seen excludes a block that only peeks in
  at the fold.

## Reading it

Useful reports to save in Umami:

- **Funnel**, 30-minute window: `front-section-seen` → `story-open` →
  `story-engaged` → `outbound`. Where front-page visitors drop off on the way
  to a newsroom.
- **Goal**: `outbound`, as a share of visitors.
- **Events → `outbound` → property `outlet`**: readers sent to each newsroom.
  The same filtered by `cross_language = true`, or broken down by `zone`, shows
  whether readers leave their own bubble.
- **Events → `front-section-seen` → `rank`**: drop-off down the front page.
- **Journey** from `*/story/*`: what readers do after a story.
- **Performance**: Core Web Vitals per page and device (`data-performance` on
  the script tag).

The site is a private alpha behind a password. Until it opens, every figure
comes from a handful of testers, and any report quoting one should give its
visitor count.

## Published statistics

`/statistik` and the section at the foot of every outlet page publish these
counts ([decision 0020](decisions/0020-published-reader-statistics.md)). They
come from the `reader_stats` table, which the daily `reader_stats` asset fills
from Umami. Setting up the view-only account it reads with is in
[`deployment.md`](deployment.md).

| Figure | Umami call | Counts |
|---|---|---|
| visitors, visits, page views | `GET stats` | browsers, visits, views |
| visitors per site language | `GET stats?path=re.^/de(/\|$)` | browsers |
| funnel steps | `GET funnels/stats`, 60-minute window | browsers reaching each step in order |
| readers who clicked out | `GET goals/stats` on `outbound` | distinct browsers |
| clicks per outlet, zone, cross-language, paywalled | `GET event-data/values` | clicks |
| readers per outlet | `GET goals/stats` filtered to `outlet = <slug>` | distinct browsers |
| an outlet's clicks by site language and placement | `GET event-data/values` filtered to `outlet = <slug>` | clicks |

Counts under 10 are published as "< 10", and when one part of a breakdown is
withheld, the next-smallest goes with it (`unbubble_core.reader_stats`).
Nothing reaches back before 2026-09-30, the first whole day with events
(`COUNTING_SINCE`). Until thirty days have been counted, the window starts
there and the page says "since".

### How the numbers were checked

On 2026-09-29, every call above ran against a throwaway Umami 3.3.1 with its
own database. It was seeded through `/api/send` with visitors whose every step
was known in advance: front-page views, story opens, reads, and outbound clicks
with known outlets, languages and placements, some readers clicking the same
outlet twice. Seeds of 60 and 600 visitors were used.

Every figure matched the seed exactly, including distinct readers per outlet
(5 clicks from 4 readers came back as 5 and 4). The asset was then run end to
end into a migrated Postgres 17: it wrote a row per period and outlet,
replaced the rolling rows on a rerun, and failed red against a website with no
page views. After an Umami upgrade, repeat this check before trusting the page.

The repeatable part is one command, which needs only Docker:

    make umami-check TO=<new version>

It runs the seed below twice, each time on a throwaway Postgres: once on a
fresh copy of the new version, and once on the version docker-compose.yml pins,
replaced by the new one on the same database so its migrations run over real
rows. It prints the 21 figures and exits non-zero if any differs from the seed
(`unbubble_pipeline.umami_check`). The end-to-end run of the asset into
Postgres is not part of it.

On 2026-12-18 it was repeated for the upgrade to Umami 3.5.1, through the
pipeline's own `Umami` client: one seed of 60 visitors (17 of them clicking
out, 22 clicks across six outlets, some outlets clicked twice by one reader),
read back as 21 figures: totals, visitors per site language, the four funnel
steps, clicks by outlet, zone and language crossing, and readers and site
languages per outlet. All 21 matched the seed on 3.3.1 and on a fresh 3.5.1
with the then-current client, which called the legacy `POST /api/reports/goal`
and `/funnel`. The client then moved to the website-scoped `GET goals/stats`
and `funnels/stats` that replace them from 3.4 (Umami has announced removal of
the legacy routes, without a date), and the same 21 figures matched again on a
fresh 3.5.1 and on a 3.3.1 database seeded first and then migrated in place by
3.5.1. The client therefore needs Umami 3.4 or later.

To keep your own visits out of the numbers, run
`localStorage.setItem('umami.disabled', 1)` once in the browser console on the
site.
