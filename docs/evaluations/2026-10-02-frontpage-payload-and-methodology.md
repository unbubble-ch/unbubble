# Front-page payload and methodology latency — 2 October 2026

## What it settled

Production served a 670 KB front page from the API and took about 2 s on every
`/v1/methodology` call. Both had one cause each, and both are fixed:

- **The front page repeated every outlet in full on every card.** 650 of the
  697 KB were `OutletRead` objects (Wikipedia summaries, logos, owners, every
  rating with its citation), 168 of them for about 30 distinct outlets, and the
  cards read six of their fields. Cards are now `StoryCard`: what a tile draws,
  plus `outlet_slugs`. The page serves each outlet once as a `CardOutlet`
  (identity, newsroom key, favicon, the cut, and the left-right rating with its
  citation). `/v1/stories` returns the same cards.
- **The methodology report parsed every validation report of the last 30 days
  per request**: 51,811 JSONB documents, 8.8 MB. The counts are now taken hourly
  by the pipeline (`methodology_report_refresh`, at :50) into
  `methodology_snapshot`; the endpoint reads the stored set and the running
  configuration. `generated_at` is when the counts were taken. The page prints
  that date. The methodology pages get a one-hour SWR rule to match.

The existing `methodology_figures_refresh` job was never involved. It stores
the embedding-map and pair samples, which the API already served from tables.
The slow part was the report, which nothing stored.

Lighthouse mobile on the home page did not move beyond its run-to-run noise.
The document is no longer what limits it (see below).

## Method

Production's application database was copied with `make sync-prod-db` on
2026-10-02 at 13:22 UTC: 96 published stories, 25,791 articles, 51,811
syntheses with a validation report in the 30-day window. The baseline was
`origin/main` at 877be0e, exported with `git archive` and run beside the change
against the same database. The baseline API needs the previous migration, so
the database was downgraded one revision for the baseline runs. Both APIs ran
as plain `uvicorn` processes (the production command, no reload). Both
frontends ran as production builds (`node .output/server/index.mjs`).

- **API:** `curl` from the same host, so no network. Each endpoint was
  requested 25 times (methodology 8), alternating between baseline and change,
  and the median is reported. Sizes are the raw body, plus `gzip -9` and
  `zstd -19` of it.
- **SSR:** the first request is the uncached render. The next six show what the
  SWR cache serves. "Transferred" is `gzip -6` and `zstd -3` of the HTML,
  close to Caddy's `encode zstd gzip` defaults.
- **Lighthouse:** Lighthouse 12.8.2, mobile preset, simulated throttling, 10
  runs per side. Runs alternated between the two builds, in both orders. A
  small Node proxy stood in for Caddy, gzipping responses and routing `/api`.
  Without it the local document goes out uncompressed, and the score measures
  something production never serves. Performance score 51 to 53 uncompressed,
  against 71 to 78 compressed.

## Results

| request | production (task) | before (local) | after (local) |
|---|---|---|---|
| API `/v1/frontpage?lang=de`, body | 670 KB | 696,736 B | **49,815 B** |
| — gzip -9 / zstd -19 | | 106 KB / 25.6 KB | 13.7 KB / 13.1 KB |
| — median time | 250–310 ms | 206 ms | 211 ms |
| API `/v1/stories?lang=de&limit=20`, body | 295 KB | 320,877 B | **21,708 B** |
| — median time | 70–370 ms | 72 ms | 63 ms |
| API story detail, body / time | 83 KB / 30 ms | 124,038 B / 21 ms | unchanged |
| API `/v1/methodology?lang=de`, median time | ~2000 ms | 1071 ms | **4 ms** |
| SSR `/de`, HTML | 731 KB | 752,283 B | **549,328 B** |
| — of which Nuxt payload | | 251 KB | 48 KB |
| — transferred, gzip -6 / zstd -3 | | 76.6 KB / 58.7 KB | **45.2 KB / 33.0 KB** |
| — first render / cached | 18 ms cached | 498 ms / 6 ms | 493 ms / 3 ms |
| SSR `/de/methodik`, first / repeat | ~2000 ms, not cached | 1311 ms / 875–1433 ms | **136 ms / 4 ms** |
| Lighthouse mobile `/de`, median of 10 | | perf 74 | perf 72 |
| — FCP / LCP / TBT | | 3692 / 4204 / 240 ms | 3589 / 4248 / 285 ms |
| — document transferred / total bytes | | 77 KB / 650 KB | 46 KB / 620 KB |

Taking the stored figures costs the pipeline about 1.1 s an hour, the same
work the API used to do on every request.

The rendered front page is the same document. With scripts removed, and the
build hashes and scoped-style ids normalised, the before and after HTML of
`/de` differ in two characters: one age label that crossed an hour between the
two requests.

## What it does not show

- **Lighthouse did not improve, and the change was not expected to move it
  much.** Script is 281 KB transferred, fonts 103 KB, and the LCP element is a
  publisher's photograph on its own CDN. The document's 31 KB saving is small
  beside those. The TBT median rose 240 → 285 ms, with ranges of 182–286 and
  225–360 ms. The main script chunk is byte-identical between the builds, the
  rendered markup is identical, and the host's load average was about 3 from
  other work throughout. So this reads as noise, but its cause was not
  isolated.
- **What is left in the HTML is the region map.** 354 of the 549 KB are 30
  copies of the same language-region SVG paths, about 12 KB per card. They
  compress to little over the wire, so they cost parse and style time rather
  than transfer. One shared `<symbol>` referenced by `<use>` would remove them.
  That was not done here.
- **`/de/methodik` is still 459 KB**, 198 KB of it the embedding-map sample in
  the payload. It is now rendered once an hour instead of on every view.
- **The front page's API time is unchanged at about 200 ms.** It is spent
  loading and ranking the corpus, not serialising, and readers do not wait for
  it: the page is served from Nitro's SWR cache.
- **Methodology figures are now up to an hour old**, and "spend today" is the
  day's spend when the figures were taken. `window_days` is no longer a query
  parameter, because only the stored 30-day window exists. Before the first run
  on a fresh database, the endpoint answers 503 rather than a page of zeros.
- **API consumers outside this repository**, if any, lose `status`,
  `language_coverage`, `topic_tags`, the coverage buckets and the full outlet
  objects from `/v1/stories` items. The outlets resolve against `/v1/outlets`.
  No consumer in `apps/web` read any of them.
- One machine, one corpus, one afternoon. Times on the VPS will differ in
  absolute terms. The sizes will not.

## Reproducing it

```
make sync-prod-db
UNBUBBLE_DATABASE_URL=postgresql+psycopg://unbubble:unbubble@localhost:5432/unbubble \
  uv run uvicorn unbubble_api.main:app --port 8010
curl -s -o /dev/null -w '%{time_total} %{size_download}\n' 'localhost:8010/v1/frontpage?lang=de'
pnpm --filter @unbubble/web build
NUXT_API_INTERNAL_BASE=http://localhost:8010 NITRO_PORT=3006 node apps/web/.output/server/index.mjs
npx lighthouse http://127.0.0.1:3006/de --only-categories=performance   # behind a gzip proxy
```

The baseline is `git archive 877be0e`, run the same way on other ports, with
the database at revision `b8d4f2a61c35`. Branch `slim-frontpage`.
