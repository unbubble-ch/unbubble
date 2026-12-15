/**
 * The site's public origin, the one source of every absolute URL it emits:
 * canonical and hreflang links, `og:url` and `og:image`, JSON-LD, the share
 * link, robots.txt, the sitemap, llms.txt and the Markdown pages.
 *
 * It is configured (`NUXT_PUBLIC_SITE_URL`), not read off the request, because
 * the request is not always there to read. Nitro renders an SWR-cached route
 * with a copy of the request that keeps only the headers named in `varies`, so
 * Host and the X-Forwarded headers are gone and `useRequestURL()` answers
 * `http://localhost`. Every cached page in production advertised
 * `http://localhost/de` as its canonical URL while the uncached Impressum was
 * right, which is the kind of split no request-derived rule can be made safe
 * against.
 *
 * Production refuses to start without it (`server/plugins/siteUrl.ts`). In
 * development an empty value falls back to the request's origin, so a Tailscale
 * address still links to itself; development has no SWR cache to lose the
 * headers in.
 */
export function parseSiteUrl(configured: string | undefined | null): string | null {
  const value = (configured ?? '').trim()
  if (!value) return null
  let url: URL
  try {
    url = new URL(value)
  } catch {
    throw new Error(`NUXT_PUBLIC_SITE_URL is not a URL: ${JSON.stringify(value)}`)
  }
  // An origin and nothing else. A path here would be prepended to every
  // route, and a query or fragment would end up inside every link.
  if (!['http:', 'https:'].includes(url.protocol) || url.pathname !== '/' || url.search || url.hash || url.username) {
    throw new Error(`NUXT_PUBLIC_SITE_URL must be a bare http(s) origin such as https://unbubble.ch, not ${JSON.stringify(value)}`)
  }
  return url.origin
}

/**
 * The configured origin, or -- only when none is configured, which production
 * does not allow -- the origin of the request being answered.
 */
export function siteOriginFrom(configured: string | undefined | null, requestOrigin: () => string): string {
  return parseSiteUrl(configured) ?? requestOrigin()
}

/**
 * The public source repository. One constant so footer, imprint, about, AI
 * page, Markdown twins and llms.txt never drift apart.
 */
export const REPO_URL = 'https://github.com/unbubble-ch/unbubble'

/**
 * A page's one address: the path without a trailing slash, except the root,
 * which is nothing but the slash. `/de/story/x/` renders the same page as
 * `/de/story/x`, so the slash form is redirected away
 * (`server/middleware/trailingSlash.ts`) and never named as canonical.
 */
export function canonicalPath(path: string): string {
  const trimmed = path.replace(/\/+$/, '')
  return trimmed === '' ? '/' : trimmed
}
