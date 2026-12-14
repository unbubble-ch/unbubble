/**
 * The index's child files, `/sitemap-pages.xml` and
 * `/sitemap-stories-YYYY-MM.xml`, answered here because they must sit at the
 * root and no route can bind a root file name without also answering `/de`
 * (`SITEMAP_FILE_PATH` in `server/utils/sitemap.ts` says why on both counts).
 *
 * Only paths of that exact shape stop here; a malformed month in that shape is
 * a 404 from `sitemapFileResponse`, and anything else starting `/sitemap-`
 * goes on to the ordinary route miss. The paths have no trailing slash and no
 * locale, so `markdown.ts` and `trailingSlash.ts` pass them through whichever
 * runs first.
 */
export default defineEventHandler(async (event) => {
  if (event.method !== 'GET' && event.method !== 'HEAD') return
  const path = event.path.split('?')[0] ?? ''
  if (!SITEMAP_FILE_PATH.test(path)) return
  return sendSitemap(event, await sitemapFileResponse(event, parseSitemapFile(path)))
})
