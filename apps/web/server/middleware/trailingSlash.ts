import { canonicalPath } from '#shared/site'

/**
 * `/de/story/x/` and `/de/story/x` render the same page, and a crawler that
 * finds both indexes two. The slash form answers with a permanent redirect to
 * the other, query string kept, so every link that ever carried a slash
 * consolidates on the one address the canonical names (`shared/site.ts`).
 *
 * Left alone: the root, which is only a slash and which @nuxtjs/i18n
 * redirects to a language; Nuxt's own `/_nuxt`, `/_icon` and `/__nuxt*`
 * paths; `/api`, which Caddy hands to FastAPI before Nuxt sees it; and any
 * path that starts with two slashes or a backslash, which a browser would read
 * as another host once the redirect stripped what follows.
 */
export default defineEventHandler((event) => {
  if (event.method !== 'GET' && event.method !== 'HEAD') return
  const [path = '', query] = splitOnce(event.path, '?')
  if (path === '/' || !path.endsWith('/')) return
  if (!/^\/[^/\\]/.test(path) || path.startsWith('/_') || path.startsWith('/api/')) return
  const target = canonicalPath(path)
  return sendRedirect(event, query === undefined ? target : `${target}?${query}`, 301)
})

function splitOnce(value: string, separator: string): [string, string | undefined] {
  const at = value.indexOf(separator)
  return at === -1 ? [value, undefined] : [value.slice(0, at), value.slice(at + 1)]
}
