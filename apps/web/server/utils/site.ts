import type { H3Event } from 'h3'
import { siteOriginFrom } from '#shared/site'

/**
 * The public origin, for absolute URLs in robots.txt, sitemaps, llms.txt and
 * the Markdown pages. The rule, and why it is configured rather than read off
 * the request, is in `shared/site.ts`.
 */
export function siteOrigin(event: H3Event): string {
  return siteOriginFrom(useRuntimeConfig(event).public.siteUrl, () => getRequestURL(event).origin)
}
