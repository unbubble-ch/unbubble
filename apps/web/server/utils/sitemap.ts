/**
 * The sitemap's XML, built from plain rows so every rule in it can be tested
 * without a server, a request or an API.
 *
 * Story pages are the entire acquisition channel -- no marketing budget, and
 * the launch press hook fires once -- so a sitemap that leaves pages out is
 * worse than a slow one.
 *
 * `/sitemap.xml` is an index, not a list of pages. One file held everything
 * until the corpus outgrew it: on 2026-12-14 (3,292 published stories) paging
 * the feed into a single file took 40 API requests and 12-14 s, produced
 * 4.3 MB, and still stopped at a cap of 2,000 stories, so 39 % of them were
 * missing from it. The index names one file per Swiss calendar month with
 * stories, read from the month's own lean endpoint, and one file for
 * everything else; no file has a cap, because a month holds what the
 * newsrooms covered in a month (1,473 stories in the largest, 2026-10), which
 * is bounded by the news rather than by the age of the corpus. The protocol's
 * own limit is 50,000 URLs a file, which at three locales a story is 16,666
 * stories in one month.
 *
 * Two decisions worth stating.
 *
 * Every URL carries `<xhtml:link rel="alternate" hreflang>` to its three
 * language versions. The pages already emit hreflang in their head, but a
 * crawler has to fetch and render a page to see that; in the sitemap it learns
 * the whole trilingual set up front. For a site whose thesis is that the three
 * language regions do not read each other, having Google understand that these
 * are the same story in three languages rather than three thin duplicates is
 * not a detail.
 *
 * A story's `lastmod` is `last_activity_at`, not first publication: a story
 * that gained a newsroom yesterday has changed and should be recrawled, and
 * that is exactly the field the pipeline maintains for it.
 *
 * No `<priority>` and no `<changefreq>`: Google ignores both, and a number we
 * invent per page type is a claim with nothing measured behind it.
 */
import type { ArchiveDay, OutletRead, SitemapStory } from '~/client'
import { ARCHIVE_PATH, dayPathOf, monthPath, pad2 } from '#shared/domain/archive'
import { LANGUAGES } from '#shared/domain/locales'

/** Static pages, in the order a reader would meet them.
 *
 * Verified against the router rather than taken from the nav labels: the media
 * index is `/outlet`, and a first draft of the sitemap listed `/medien` because
 * that is what the link says. A 404 inside a sitemap spends crawl budget and
 * shows up in Search Console as our error.
 */
export const SITEMAP_PAGES = ['', '/outlet', '/balance', '/statistik', '/methodik', '/ai', '/about', '/impressum'] as const

/**
 * The child files sit at the site root, beside the index, because the
 * protocol scopes a sitemap file to URLs at or below its own directory: a
 * `/sitemaps/stories-2026-12.xml` listing `/de/story/...` would be out of
 * scope, and a Search Console submission only papers over that for Google,
 * while Bing and every other consumer read the index from robots.txt.
 *
 * They are served by `server/middleware/sitemapFiles.ts`, not by a route:
 * Nitro's router (radix3) binds a parameter only to a whole path segment, so
 * `sitemap-stories-[month].xml.ts` never binds, and a root-level `[file].ts`
 * would also answer `/de`, `/fr` and `/it`.
 */
export const SITEMAP_FILE_PATH = /^\/sitemap-(pages|stories-\d{4}-\d{2})\.xml$/

/** A URL entry: the locale-free path, and when it last changed if that is known. */
export interface SitemapEntry {
  path: string
  lastmod?: string | null
}

/** A Swiss calendar month with stories, and the latest change to any of them. */
export interface SitemapMonth {
  year: number
  month: number
  lastmod: string
}

/** What a child file name asks for. */
export type SitemapFile = { kind: 'pages' } | { kind: 'stories', year: number, month: number }

/**
 * The five characters XML reserves. A slug is `[a-z0-9-]` today, but that is
 * the API's rule, and a builder that relied on it would emit a malformed file
 * the day it changed rather than an escaped one.
 */
export function xmlEscape(value: string): string {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&apos;')
}

/** `2026-12`, the form a month takes in a file name. */
export function monthKey(year: number, month: number): string {
  return `${year}-${pad2(month)}`
}

/** The child file for one month's stories, as a root path. */
export function storiesFilePath(year: number, month: number): string {
  return `/sitemap-stories-${monthKey(year, month)}.xml`
}

export const PAGES_FILE_PATH = '/sitemap-pages.xml'

/**
 * Reads a child file's path. Anything that is not exactly
 * `/sitemap-pages.xml` or `/sitemap-stories-YYYY-MM.xml` with a real month is
 * `null`, which is answered with a 404 rather than a guess at what was meant.
 */
export function parseSitemapFile(path: string): SitemapFile | null {
  if (path === PAGES_FILE_PATH) return { kind: 'pages' }
  const match = /^\/sitemap-stories-(\d{4})-(\d{2})\.xml$/.exec(path)
  if (!match) return null
  const year = Number(match[1])
  const month = Number(match[2])
  if (month < 1 || month > 12) return null
  return { kind: 'stories', year, month }
}

/** The later of two timestamps, compared as instants: the API's fractional seconds vary in length, so string order is not time order. */
function later(a: string, b: string): string {
  return Date.parse(b) > Date.parse(a) ? b : a
}

/**
 * The months that have stories, newest first, each with the latest
 * `last_activity_at` among its days. The days are the API's Swiss calendar
 * days, so a month is the first seven characters of a day and no time zone is
 * worked out again here.
 */
export function monthsFromDays(days: ArchiveDay[]): SitemapMonth[] {
  const months = new Map<string, SitemapMonth>()
  for (const day of days) {
    const key = day.date.slice(0, 7)
    const seen = months.get(key)
    if (seen) {
      seen.lastmod = later(seen.lastmod, day.last_activity_at)
    } else {
      months.set(key, { year: Number(key.slice(0, 4)), month: Number(key.slice(5, 7)), lastmod: day.last_activity_at })
    }
  }
  return [...months.values()].sort((a, b) => b.year - a.year || b.month - a.month)
}

const URLSET_OPEN = [
  '<?xml version="1.0" encoding="UTF-8"?>',
  '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"',
  '        xmlns:xhtml="http://www.w3.org/1999/xhtml">'
]

function alternates(site: string, path: string): string[] {
  const links = LANGUAGES.map(
    code => `    <xhtml:link rel="alternate" hreflang="${code}" href="${xmlEscape(`${site}/${code}${path}`)}"/>`
  )
  // x-default points at the default locale rather than a language-neutral URL,
  // because prefix routing means no language-neutral URL exists.
  links.push(`    <xhtml:link rel="alternate" hreflang="x-default" href="${xmlEscape(`${site}/de${path}`)}"/>`)
  return links
}

/** One `<url>` per locale, each naming all three versions and the default. */
function urlEntries(site: string, entry: SitemapEntry): string[] {
  const links = alternates(site, entry.path)
  return LANGUAGES.flatMap(code => [
    '  <url>',
    `    <loc>${xmlEscape(`${site}/${code}${entry.path}`)}</loc>`,
    ...(entry.lastmod ? [`    <lastmod>${xmlEscape(entry.lastmod)}</lastmod>`] : []),
    ...links,
    '  </url>'
  ])
}

/** A `<urlset>` of the given entries, each in all three locales. */
export function buildUrlset(site: string, entries: SitemapEntry[]): string {
  return [...URLSET_OPEN, ...entries.flatMap(entry => urlEntries(site, entry)), '</urlset>', ''].join('\n')
}

/** The index: the pages file, then one file per month, newest first. */
export function buildSitemapIndex(site: string, months: SitemapMonth[]): string {
  const newest = months[0]?.lastmod
  const child = (path: string, lastmod?: string) => [
    '  <sitemap>',
    `    <loc>${xmlEscape(`${site}${path}`)}</loc>`,
    ...(lastmod ? [`    <lastmod>${xmlEscape(lastmod)}</lastmod>`] : []),
    '  </sitemap>'
  ]
  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    // The pages file changes whenever a day is added to the archive, so its
    // newest day is its lastmod; outlet profiles change too rarely to date.
    ...child(PAGES_FILE_PATH, newest),
    ...months.flatMap(m => child(storiesFilePath(m.year, m.month), m.lastmod)),
    '</sitemapindex>',
    ''
  ].join('\n')
}

/** One month's story pages. */
export function storyEntries(stories: SitemapStory[]): SitemapEntry[] {
  return stories.map(story => ({ path: `/story/${encodeURIComponent(story.slug)}`, lastmod: story.lastmod }))
}

/**
 * The publishers behind the outlets, once each: several titles share an owner
 * (Blick and Blick Romandie are both Ringier's), and the publisher page is the
 * owner's, so listing it per outlet would name the same URL twice.
 */
export function publisherSlugs(outlets: OutletRead[]): string[] {
  return [...new Set(outlets.map(outlet => outlet.newsroom.owner.slug))].sort()
}

/**
 * Everything that is not a story: the static pages, every outlet profile and
 * publisher page, and the archive, whose index, months and days are the
 * archive's own routes, spelled by the same functions the archive pages link
 * with (`shared/domain/archive.ts`), so the sitemap cannot list an address
 * the pages would answer with a 404.
 *
 * Outlet profiles are real content, not navigation: ownership, the ratings
 * with their citations, and the answer to "who are you to call NZZ
 * right-leaning" (docs/product.md 8.3).
 */
export function pageEntries(outlets: OutletRead[], days: ArchiveDay[]): SitemapEntry[] {
  const months = monthsFromDays(days)
  return [
    ...SITEMAP_PAGES.map(path => ({ path })),
    ...outlets.map(outlet => ({ path: `/outlet/${encodeURIComponent(outlet.slug)}` })),
    ...publisherSlugs(outlets).map(slug => ({ path: `/publisher/${encodeURIComponent(slug)}` })),
    { path: ARCHIVE_PATH, lastmod: months[0]?.lastmod ?? null },
    ...months.map(m => ({ path: monthPath(m), lastmod: m.lastmod })),
    // A date the API should never send is left out rather than listed under a guess.
    ...days.flatMap((day) => {
      const path = dayPathOf(day.date)
      return path ? [{ path, lastmod: day.last_activity_at }] : []
    })
  ]
}

/** A finished response, kept free of h3 so the failure rule can be tested as a function. */
export interface SitemapResponse {
  status: number
  headers: Record<string, string>
  body: string
}

/**
 * Browsers and crawlers may keep a file for 15 minutes, half the pipeline's
 * publishing cadence; the server-side cache in front of the API has the same
 * age (`SITEMAP_CACHE_SECONDS`).
 */
export const SITEMAP_CACHE_SECONDS = 900

/** How long a crawler is asked to wait after a 503 before asking again. */
export const SITEMAP_RETRY_AFTER_SECONDS = 300

/**
 * Runs a sitemap's build and turns its outcome into a response.
 *
 * A build that cannot read the API is a 503 with `Retry-After`, never a 200
 * with whatever was fetched before the failure: a crawler retries a 503, but
 * it trusts a 200, and a sitemap that silently omits pages tells it those
 * pages are gone. `null` from the build means the file does not exist (a
 * month with no stories) and is a 404.
 */
export async function sitemapResponse(label: string, build: () => Promise<string | null>): Promise<SitemapResponse> {
  let body: string | null
  try {
    body = await build()
  } catch (error) {
    // Every failure here is an API that could not be read, and it is made
    // visible twice: in the server log, and to the crawler as a 503.
    console.error(`[sitemap] ${label}: the API could not be read, answering 503`, error)
    return {
      status: 503,
      headers: {
        'content-type': 'text/plain; charset=utf-8',
        'cache-control': 'no-store',
        'retry-after': String(SITEMAP_RETRY_AFTER_SECONDS)
      },
      body: 'Sitemap temporarily unavailable.\n'
    }
  }
  if (body === null) {
    return { status: 404, headers: { 'content-type': 'text/plain; charset=utf-8' }, body: 'No such sitemap.\n' }
  }
  return {
    status: 200,
    headers: {
      'content-type': 'application/xml; charset=utf-8',
      'cache-control': `public, max-age=${SITEMAP_CACHE_SECONDS}`
    },
    body
  }
}
