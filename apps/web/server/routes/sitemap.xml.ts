/**
 * `/sitemap.xml`, which was a 404 while hundreds of story pages existed.
 *
 * Story pages are the entire acquisition channel — no marketing budget, and the
 * launch press hook fires once — so nothing in the plan is worth more per hour
 * spent than telling a crawler these pages exist.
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
 * `lastmod` is `last_activity_at`, not first publication: a story that gained a
 * newsroom yesterday has changed and should be recrawled, and that is exactly
 * the field the pipeline maintains for it.
 */
const LOCALES = ['de', 'fr', 'it'] as const

interface StoryRow {
  slug: string
  last_activity_at?: string | null
  first_published_at?: string | null
}

interface OutletRow {
  slug: string
}

/** Static pages, in the order a reader would meet them.
 *
 * Verified against the router rather than taken from the nav labels: the media
 * index is `/outlet`, and a first draft of this file listed `/medien` because
 * that is what the link says. A 404 inside a sitemap spends crawl budget and
 * shows up in Search Console as our error.
 */
const PAGES = ['', '/outlet', '/balance', '/methodik', '/impressum'] as const

function alternates(site: string, path: string): string {
  const links = LOCALES.map(
    code => `    <xhtml:link rel="alternate" hreflang="${code}" href="${site}/${code}${path}"/>`
  )
  // x-default points at the default locale rather than a language-neutral URL,
  // because prefix routing means no language-neutral URL exists.
  links.push(`    <xhtml:link rel="alternate" hreflang="x-default" href="${site}/de${path}"/>`)
  return links.join('\n')
}

function urlEntry(site: string, path: string, lastmod?: string | null, priority = '0.5'): string {
  return LOCALES.map(code =>
    [
      '  <url>',
      `    <loc>${site}/${code}${path}</loc>`,
      lastmod ? `    <lastmod>${lastmod}</lastmod>` : null,
      `    <priority>${priority}</priority>`,
      alternates(site, path),
      '  </url>'
    ]
      .filter(Boolean)
      .join('\n')
  ).join('\n')
}

export default defineEventHandler(async (event) => {
  const site = siteOrigin(event)
  const config = useRuntimeConfig()

  // Straight to the API over the Compose network, the same path SSR uses. A
  // sitemap is generated on the server and never needs the browser client.
  // Every published story, paged at the API's maximum of 50: with several
  // hundred stories published, one page of 50 was silently telling crawlers
  // the rest did not exist. Capped at 40 pages (2000 stories); past that the
  // sitemap should be split into an index, not grown.
  const stories: StoryRow[] = []
  try {
    for (let offset = 0; offset < 2000; offset += 50) {
      const page = await $fetch<{ items: StoryRow[] }>('/stories', {
        baseURL: config.apiInternalBase,
        query: { language: 'de', limit: 50, offset }
      })
      const items = page.items ?? []
      stories.push(...items)
      if (items.length < 50) break
    }
  } catch {
    // A sitemap listing what was fetched so far is still a valid sitemap, and
    // far better than a 500 that teaches the crawler to stop asking.
  }

  // Outlet profiles are real content, not navigation: ownership, the ratings
  // with their citations, and the answer to "who are you to call NZZ
  // right-leaning" (CLAUDE.md 8.3). Eleven of them in three languages.
  let outlets: OutletRow[]
  try {
    outlets = await $fetch<OutletRow[]>('/outlets', { baseURL: config.apiInternalBase })
  } catch {
    outlets = []
  }

  const body = [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"',
    '        xmlns:xhtml="http://www.w3.org/1999/xhtml">',
    ...PAGES.map(path => urlEntry(site, path, null, path === '' ? '1.0' : '0.3')),
    ...stories.map(story =>
      urlEntry(
        site,
        `/story/${story.slug}`,
        story.last_activity_at ?? story.first_published_at ?? null,
        '0.8'
      )
    ),
    ...outlets.map(outlet => urlEntry(site, `/outlet/${outlet.slug}`, null, '0.6')),
    '</urlset>',
    ''
  ].join('\n')

  setHeader(event, 'content-type', 'application/xml; charset=utf-8')
  setHeader(event, 'cache-control', 'public, max-age=900')
  return body
})
