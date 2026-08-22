import type { H3Event } from 'h3'

/**
 * The public origin, for absolute URLs in robots.txt, sitemaps and JSON-LD.
 *
 * Derived from the request rather than configured, so a preview deployment or a
 * Tailscale address emits its own URLs instead of advertising production ones — a
 * sitemap that lists a host the crawler did not ask about is worse than no
 * sitemap. `x-forwarded-proto` is what Caddy sets in front of us.
 */
export function siteOrigin(event: H3Event): string {
  const host
    = getRequestHeader(event, 'x-forwarded-host')
      ?? getRequestHeader(event, 'host')
      ?? 'unbubble.ch'
  const local = host.startsWith('localhost') || /^\d+\.\d+\.\d+\.\d+/.test(host)
  const proto = getRequestHeader(event, 'x-forwarded-proto') ?? (local ? 'http' : 'https')
  return `${proto}://${host}`
}
