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
`blind-spots`, `all_three_languages`, `language-borders` and `balance`. On a
story page they are `instrument`, `shared-facts`, `insight`, `blind-spots`,
`sources` and `end`.

`placement` says which outbound link was used. `lead` is the headline of a
newsroom's article in the source list and `more` is one of its further pieces.
`copy` is the same text at another masthead, `rerun` is a republication,
`insight` is a newsroom named in «Was auffällt», and `photo-credit` is the
credit on a preview picture.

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

To keep your own visits out of the numbers, run
`localStorage.setItem('umami.disabled', 1)` once in the browser console on the
site.
