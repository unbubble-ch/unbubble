/**
 * `/sitemap.xml`, the sitemap index that `robots.txt` names: the pages file and
 * one story file per Swiss calendar month with stories. Why it is split, and
 * what every file in it carries, is in `server/utils/sitemap.ts`.
 *
 * The months come from `/v1/archive/days`, so the index and the archive pages
 * agree on which months exist; a month file the index does not name answers
 * 404 rather than an empty list.
 */
export default defineEventHandler(async (event) => {
  const site = siteOrigin(event)
  const response = await sitemapResponse('index', async () =>
    buildSitemapIndex(site, monthsFromDays(await sitemapArchiveDays()))
  )
  return sendSitemap(event, response)
})
