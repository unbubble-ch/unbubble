import { siteOriginFrom } from '#shared/site'

/**
 * The public origin every absolute URL on a page is built from. The rule, and
 * why it is configured rather than read off the request, is in
 * `shared/site.ts`; the request is consulted only in development, where no
 * origin is configured.
 */
export function useSiteOrigin(): string {
  return siteOriginFrom(useRuntimeConfig().public.siteUrl, () => useRequestURL().origin)
}
