import type { H3Event } from 'h3'
import type { ArchiveDay, OutletRead, SitemapStory } from '~/client'
import { listArchiveDays, listOutlets, listSitemapStories } from '~/client/sdk.gen'

/**
 * The API rows the sitemap files are built from, cached in Nitro's storage so a
 * crawler fetching the index and every month file in a row costs the API one
 * read per file every 15 minutes rather than one per request.
 *
 * The data is cached, not the response. A cached event handler renders from a
 * copy of the request without its headers (`shared/site.ts`), and it replaces
 * the route's own `cache-control` with its `s-maxage`; caching the rows leaves
 * the origin, the status and the headers to the live request.
 *
 * A read that fails throws and stores nothing, so an outage is never cached.
 * While an older copy exists it is served stale and the failed refresh is
 * logged by Nitro (`[cache] SWR handler error`): a complete list that is up to
 * one refresh old is still true, unlike a partial one. With no copy at all the
 * error reaches `sitemapResponse`, which answers 503.
 */
const CACHE = { maxAge: SITEMAP_CACHE_SECONDS, swr: true, group: 'sitemap' }

export const sitemapArchiveDays = defineCachedFunction(async (): Promise<ArchiveDay[]> => {
  const { data } = await listArchiveDays({ client: apiClient(), throwOnError: true })
  return data
}, { ...CACHE, name: 'archive-days', getKey: () => 'all' })

export const sitemapOutlets = defineCachedFunction(async (): Promise<OutletRead[]> => {
  const { data } = await listOutlets({ client: apiClient(), throwOnError: true })
  return data
}, { ...CACHE, name: 'outlets', getKey: () => 'all' })

export const sitemapMonthStories = defineCachedFunction(async (year: number, month: number): Promise<SitemapStory[]> => {
  const { data } = await listSitemapStories({ client: apiClient(), query: { year, month }, throwOnError: true })
  return data
}, { ...CACHE, name: 'month-stories', getKey: (year: number, month: number) => monthKey(year, month) })

/** Writes a built response onto the live request. */
export function sendSitemap(event: H3Event, response: SitemapResponse): string {
  setResponseStatus(event, response.status)
  for (const [name, value] of Object.entries(response.headers)) setHeader(event, name, value)
  return response.body
}

/**
 * One child file of the index, answered on the live request: the pages file,
 * or one month's stories. `null` (a path that is no child file) is a 404.
 */
export async function sitemapFileResponse(event: H3Event, file: SitemapFile | null): Promise<SitemapResponse> {
  if (!file) return sitemapResponse('unknown file', async () => null)
  const site = siteOrigin(event)

  if (file.kind === 'pages') {
    return sitemapResponse('pages', async () => {
      const [outlets, days] = await Promise.all([sitemapOutlets(), sitemapArchiveDays()])
      return buildUrlset(site, pageEntries(outlets, days))
    })
  }

  return sitemapResponse(`stories ${monthKey(file.year, file.month)}`, async () => {
    // The index is the authority on which months exist, so a month it does
    // not name is a 404 before the API is asked: answering 200 with an empty
    // urlset would tell a crawler that a file it was never given is valid and
    // empty, and a year outside the API's range would come back as a 422 and
    // be mistaken for an outage.
    const months = monthsFromDays(await sitemapArchiveDays())
    if (!months.some(m => m.year === file.year && m.month === file.month)) return null
    const stories = await sitemapMonthStories(file.year, file.month)
    return stories.length ? buildUrlset(site, storyEntries(stories)) : null
  })
}
