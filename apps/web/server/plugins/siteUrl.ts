import { parseSiteUrl } from '#shared/site'

/**
 * Production does not start without its public origin. Without it every
 * cached page would fall back to the origin Nitro's cache sees, which is
 * `http://localhost` (`shared/site.ts`), and the first sign would be a search
 * engine indexing the wrong host. A malformed value fails here as well, rather
 * than inside the first render that builds a link from it.
 */
export default defineNitroPlugin(() => {
  const origin = parseSiteUrl(useRuntimeConfig().public.siteUrl)
  if (!origin && !import.meta.dev) {
    throw new Error('NUXT_PUBLIC_SITE_URL is required in production, e.g. https://unbubble.ch (docs/deployment.md)')
  }
})
