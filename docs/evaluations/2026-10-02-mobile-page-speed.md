# Mobile page speed: cold cache, region maps, front-page script — 2 October 2026

## What it settled

Three changes, each on its own branch off `main` at 503446b, each measured
against that commit:

- **`warm-caches-after-deploy`**: the release renders `/de`, `/fr`, `/it`
  and the ten newest stories in each language into the web container's
  page cache before any reader arrives. Locally the first `/de` after a
  restart took a median 546 ms. Once warmed it takes 7 ms, and the warm-up
  itself takes about 3 s. A failed warm-up is a workflow warning, not a
  failed release. `docs/deployment.md` now says how to hash the alpha
  password at bcrypt cost 10 and why.
- **`region-map-symbol`**: the front page's 34 region maps reference one
  set of shapes instead of carrying a copy each. The `/de` HTML falls from
  606 to 228 KB, and from 46.9 to 37.8 KB under gzip. HTML parsing gets
  29% faster, but layout gets 11% slower, so main-thread time is about
  even. Rendering is pixel-identical.
- **`lazy-front-page-js`**: everything below the lead hydrates as it nears
  the viewport. Lighthouse mobile goes from 79 to 83 and its blocking time
  from 159 to 73 ms. On a phone-speed CPU in Chromium the longest task falls
  from 359 to 223 ms. Two other candidates were measured and left out:
  prefetching links on interaction, and preloading fonts.

None of the three brings the front page close to the Phase 10 target of
Lighthouse 95. What is left is the script, which is the framework rather than
anything the page could defer (below), and Lighthouse's simulated FCP.

**A defect found on the way, not fixed here.** On every route with an SWR
rule (front pages, stories, outlets, methodology), the canonical link,
hreflang, `og:url`, `og:image` and the JSON-LD `@id` read `http://localhost/…`,
whatever host the request carried. Nitro's cache renders from a synthetic
request that drops every header it was not told `varies`, so `useRequestURL()`
sees no host. `/de/impressum`, which is not cached, is correct. This was
observed on the local production build. Production uses the same rules, so it
is almost certainly affected: a shared story card would point its image at
localhost. The fix is either a `varies` list on the cache rules or a
configured public origin. With a `varies` list, the warm-up's `Host` and
`X-Forwarded-Proto` headers decide which cache entry it fills, which is why it
sends Caddy's.

## Method

A copy of production's application database taken on 2026-10-02 (25,803
articles, 105 published stories), restored into the local stack. One API
(`uvicorn`, the production command) served every variant. Each variant was a
production build (`node .output/server/index.mjs`) on its own port, behind
the same small Node proxy, which stands in for Caddy's `encode zstd gzip` and
its `/api` route. One laptop, with a load average of about 1.3 to 1.7 from
other work throughout.

- **Lighthouse** 12.8.2, mobile preset, simulated throttling (4x CPU,
  150 ms RTT, 1.6 Mbit/s). Variants alternated, and the starting variant
  rotated each round. Medians are reported, with the run count.
- **Real Chromium** (Playwright 1.55): a 390 × 844 phone viewport, 4x CPU
  slowdown and a 150 ms, 1.6 Mbit/s link through DevTools. Long tasks come
  from a `longtask` PerformanceObserver, up to load + 3 s. "Tap to story" is
  the time from tapping the first story in «Zuletzt», after scrolling to it,
  until the story page's headline exists. That checks client-side navigation,
  which a prefetch change could slow.
- **Traces**: Chromium DevTools traces with 4x CPU and script disabled. The
  durations of the `ParseHTML`, `UpdateLayoutTree`, `Layout` and `Paint`
  events on the renderer's main thread are summed per load, and the median of
  15 loads is reported.
- **Rendering**: full-page screenshots at 390 px (2x) and 1280 px in Chromium
  and Firefox, compared pixel by pixel. WebKit would not start on this host
  for lack of system libraries, so Safari is unverified. Each region map's box,
  `aria-label`, `<title>` texts and computed fill and stroke were also
  compared, and so was its hover label.
- **Cold render**: the server was restarted before every request, and the
  first `/de` was timed with `curl`.
- **Bundle**: `nuxi analyze` (rollup visualiser) on the production build. The
  page's `modulepreload` links were mapped to chunk names through Nuxt's
  precomputed client manifest.

## Results

### Where the front page's bytes and time go (baseline)

| | measured |
|---|---|
| `/de` HTML | 605,624 B; 46.9 KB gzip -6; 33.5 KB zstd -3 |
| region maps in it | 34 maps, 410,439 B |
| script preloaded by `/de` | 25 chunks, 610 KB raw, 211 KB gzip |
| script fetched later by visible links | about 65 KB (Lighthouse: 281 KB script in all) |
| largest eager chunks (raw / gzip) | entry 206 / 66 KB; `tv` (tailwind-variants, vue-i18n, pinia) 117 / 40 KB; `nuxt` (Vue runtime) 94 / 36 KB; `components` (`@iconify/vue`, icon bundle) 50 / 16 KB; `ready` (runtime-dom, router) 41 / 16 KB; the page itself 25 / 8 KB |
| fonts | 103 KB: two latin files, Newsreader and Schibsted Grotesk regular. Both are variable, so one file covers every weight. Italic and the latin-ext, cyrillic and vietnamese files are never fetched, because of their `unicode-range`. `font-display: swap` is set throughout |
| i18n | `/_i18n/…/de/messages.json`, 26 KB, fetched before hydration, plus the message compiler in `tv` |
| LCP element | the lead's publisher photograph, already `loading="eager"`, `fetchpriority="high"`, `decoding="sync"`. Lighthouse splits its LCP as TTFB 10%, load delay 0%, load time 0% and render delay 90%: the image is in time, and the paint waits for FCP |
| other images | 18 of 19 `loading="lazy"`; the 19th is the lead |

No chart, map or graph library, no methodology figure and no analytics code
is in the front page's eager script. The figures and maps are hand-written
SVG components, and Umami is a `defer` script from its own host. The longest
task on the page (about 0.4 s at 4x CPU) is hydration.

### 1. `warm-caches-after-deploy`

| | production, reported | local, before | local, after warm-up |
|---|---:|---:|---:|
| first `/de` after a restart | ~1.1 s | 546 ms (472–858, 7 restarts) | 7 ms |
| first story page after a restart | | 180 ms (136–231) | 3 ms |
| warm-up, 33 pages, 3 at a time | | | 2.9 s (2.4–3.4) |
| first authenticated request, bcrypt cost 14 | ~1.2 s | | |
| the same at cost 10 | 185 ms | | |

Hashing in the Caddy 2.11.3 image on this laptop, container start
subtracted: about 0.1 s at cost 10 and about 2.2 s at cost 14. A failed
listing (API unreachable) and an unreachable web server were both run against
the script: each prints `FAILED` lines and exits 1. The release then prints a
`::warning::` and carries on.

### 2. `region-map-symbol`

| | before | after |
|---|---:|---:|
| `/de` HTML, raw | 605,624 B | **228,496 B** |
| — gzip -6 / zstd -3 | 46,897 / 33,493 B | **37,819** / 32,921 B |
| story page, gzip -6 | 37,675 B | 37,728 B |
| `/de/impressum` (no map), gzip -6 | 10,497 B | 13,571 B |
| cold render of `/de` | 374 ms | 358 ms |
| trace, no script: ParseHTML | 42 ms | **30 ms** |
| — style recalculation | 81 ms | 74 ms |
| — layout | 151 ms | **167 ms** |
| — paint | 25 ms | 20 ms |
| Lighthouse (7 runs): perf / TBT | 79 / 182 ms | 80 / 183 ms |
| — LCP | 3855 ms | 3706 ms (6 of 7 runs at 3702–3711) |
| real Chromium (7 loads): longest task / TBT | 359 / 398 ms | 372 / 436 ms |
| screenshots, 3 pages × 2 widths × 2 engines | | 0 differing pixels inside any map |

zstd had already compressed the repeated paths away. Every Chromium and
Firefox that sends `zstd` gets almost nothing from the change in transfer.
Clients that only take gzip save 9 KB. Every `<use>` instantiates its own
shadow tree, so layout costs more while parsing costs less. The page now
carries less, and Lighthouse's LCP moved by about 150 ms, consistently. In a
real browser the main thread is not faster, and the blocking time was
slightly worse in this sample. Pages without a map now carry the shapes
too, about 3 KB compressed.

The only full-page pixel differences came from the lazy-loaded publisher
photographs, which were captured on one side and not yet on the other.

### 3. `lazy-front-page-js`

Each candidate was built and measured separately against the baseline, and
then the shipped combination:

| variant | Lighthouse perf | TBT | LCP | script | real Chromium: longest task / TBT | tap to story |
|---|---:|---:|---:|---:|---:|---:|
| baseline | 79 | 172 ms | 3860 ms | 281 KB | 384 / 397 ms | 1078 ms |
| prefetch on interaction only | 79 | 170 ms | 3856 ms | **216 KB** | 388 / 412 ms | **1770 ms** |
| hydrate below the lead on visible | **82** | **68 ms** | 3863 ms | 278 KB | **219 / 260 ms** | 1114 ms |
| preload the two latin fonts (hand-written links) | 82 | 166 ms | **3671 ms** | 281 KB | | |
| *shipped: lazy hydration, read-mark fix* | **83** | **73 ms** | 3855 ms | 278 KB | **223 / 244 ms** | 1138 ms |

7 runs and 7 loads per variant. The shipped row was measured later, in its
own pairing: 9 Lighthouse runs against 9 more baseline runs (79, TBT
159 ms), and 7 browser loads against a baseline of 359 / 398 ms and 1093 ms.

- **Lazy hydration** is the one that moves the main thread, so it ships.
  The hidden layout copy (phone and desktop grids of the blind spots and the
  regions) is never hydrated at all.
- **It needed a read-mark fix.** A tile that hydrates after the marks are
  loaded disagreed with the server's markup, and a production build keeps the
  server's class. Read stories stayed black: 4 of 23 «Zuletzt» links showed as
  read, against 12 of 23 before. `useReadMarks` now reports nothing until
  each caller has mounted. After that fix the counts match the baseline in
  every section.
- **Prefetch on interaction** saves the 65 KB of script the visible links
  pull in after load, but it does not change blocking time, and it makes a
  tap to a story about 0.7 s slower on this link. Left out.
- **Preloading the fonts** takes about 190 ms off LCP, and layout shift goes
  from 0.003 to 0. But `@nuxt/fonts` 0.14 (the newest release) preloads one
  face per family, its "top priority" one, which here is Schibsted Grotesk
  bold italic latin-ext and a Newsreader extension subset: the wrong files.
  Hand-written links name hashed files that change whenever Google updates a
  font, and they would then 404 silently. Left out until `@nuxt/fonts` ships
  per-subset preloading, which its main branch documents.

FCP in Lighthouse is bimodal on every variant, about 3.07 s or 3.52 s, from
one run to the next. The FCP medians in these tables therefore say nothing,
and none is claimed.

## What it does not show

- One laptop, and a proxy instead of Caddy. Production's absolute times
  differ: its uncached `/de` took about 1.1 s, against 0.4–0.5 s here. The
  ratios and the byte counts carry over.
- Lighthouse's throttling is simulated. The real-Chromium runs use DevTools
  throttling on a fast machine. Neither is a phone. Nine runs separate the
  TBT change from the noise (46–99 ms against 150–236 ms, no overlap), but
  seven do not separate the region map's ±40 ms.
- Safari was not measured, and WebKit could not run. `<use>` with
  `vector-effect="non-scaling-stroke"` on the referenced path rendered
  identically in Chromium and Firefox. If it does not in Safari, the seams
  between regions draw thinner, which is cosmetic.
- The warm-up was measured against a local server, not through a release.
  The `docker compose exec … node -` path is exercised for the first time by
  the next deploy, where a failure would surface as the warning.
- Only the front page was changed or measured for script. The story page,
  where readers from search land, loads its own chunk of about 110 KB raw,
  31 KB gzip (floating-ui and the source list), which was not examined.
- What stays eager is framework: Vue, the router, unhead, Nuxt UI's
  tailwind-variants, vue-i18n and its message compiler, and the icon
  runtime. Dropping the message compiler needs every message precompiled,
  and the module fetches them as JSON at runtime. That was not tried.

## Reproducing it

```
docker compose -p unbubble -f docker-compose.yml -f docker-compose.dev.yml \
  -f <override publishing postgres on 127.0.0.1:15432> up -d --no-deps postgres
UNBUBBLE_DATABASE_URL=postgresql+psycopg://unbubble:unbubble@localhost:15432/unbubble \
  uv run uvicorn unbubble_api.main:app --port 8020
pnpm --filter @unbubble/web build      # once per branch; copy .output aside
NUXT_API_INTERNAL_BASE=http://localhost:8020 NITRO_PORT=3101 node <output>/server/index.mjs
npx lighthouse@12.8.2 http://127.0.0.1:<proxy>/de --only-categories=performance   # behind a gzip/zstd proxy
WARM_WEB=http://127.0.0.1:3101 NUXT_API_INTERNAL_BASE=http://localhost:8020 \
  node --input-type=module - < deploy/scripts/warm-web-cache.mjs
```

Baseline 503446b; branches `warm-caches-after-deploy`, `region-map-symbol`,
`lazy-front-page-js`. The proxy, the Lighthouse loop, the trace, screenshot,
hover, read-mark and navigation scripts were scratch files and are not in
the repository.
