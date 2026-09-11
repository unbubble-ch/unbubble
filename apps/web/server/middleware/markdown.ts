import { isLocale } from '#shared/domain/locales'
import { getBalanceReport, getMethodologyReport, getOutlet, getPublisher, getStory, listOutlets, listStories } from '~/client/sdk.gen'

/**
 * Markdown for every reader-facing page.
 *
 * Triggered by a `.md` suffix on the page URL or by `Accept: text/markdown`
 * on the page URL itself -- the latter is what agent tooling sends when it
 * would rather read than render. Anything else falls through to Nuxt.
 *
 * A middleware rather than routes, because Nitro binds no dynamic segment
 * that carries a suffix, and content negotiation has to intercept the HTML
 * route's own path anyway.
 */
const PAGE = /^\/(de|fr|it)(?:\/(story|outlet|publisher)\/([a-z0-9-]+?)|\/(outlet|balance|methodik|impressum))?(\.md)?$/

export default defineEventHandler(async (event) => {
  if (event.method !== 'GET' && event.method !== 'HEAD') return
  const path = event.path.split('?')[0] ?? ''
  const match = PAGE.exec(path)
  if (!match) return
  const [, locale, kind, slug, page, suffix] = match
  if (!isLocale(locale)) return

  const accept = getRequestHeader(event, 'accept') ?? ''
  // `text/markdown` must rank above `text/html`: a browser advertises
  // neither, and a client sending both wants whichever comes first.
  const wantsMarkdown = accept.includes('text/markdown') && (!accept.includes('text/html') || accept.indexOf('text/markdown') < accept.indexOf('text/html'))
  if (!suffix && !wantsMarkdown) return

  const site = siteOrigin(event)
  const config = useRuntimeConfig()
  const client = apiClient()
  const notFound = () => createError({ statusCode: 404, statusMessage: 'Not found' })

  let body: string
  try {
    if (kind === 'story' && slug) {
      const { data } = await getStory({ client, path: { slug }, query: { lang: locale }, throwOnError: true })
      body = storyMarkdown(data, locale, site)
    } else if (kind === 'outlet' && slug) {
      const { data } = await getOutlet({ client, path: { slug }, throwOnError: true })
      body = outletMarkdown(data, locale, site)
    } else if (kind === 'publisher' && slug) {
      const { data } = await getPublisher({ client, path: { slug }, throwOnError: true })
      body = publisherMarkdown(data, locale, site)
    } else if (page === 'outlet') {
      const { data } = await listOutlets({ client, throwOnError: true })
      body = outletsMarkdown(data, locale, site)
    } else if (page === 'balance') {
      const { data } = await getBalanceReport({ client, query: { lang: locale }, throwOnError: true })
      body = balanceMarkdown(data, locale, site)
    } else if (page === 'methodik') {
      const [report, outlets] = await Promise.all([
        getMethodologyReport({ client, throwOnError: true }),
        listOutlets({ client, throwOnError: true })
      ])
      body = methodologyMarkdown(report.data, outlets.data, locale, site)
    } else if (page === 'impressum') {
      const report = await getMethodologyReport({ client, throwOnError: true }).then(r => r.data).catch(() => null)
      body = imprintMarkdown({
        name: String(config.public.operatorName ?? ''),
        address: String(config.public.operatorAddress ?? '').split('|').map(s => s.trim()).filter(Boolean),
        person: String(config.public.operatorPerson ?? ''),
        uid: String(config.public.operatorUid ?? ''),
        register: String(config.public.operatorRegister ?? ''),
        email: String(config.public.operatorEmail ?? '')
      }, report, locale, site)
    } else {
      const { data } = await listStories({ client, query: { lang: locale, limit: 50 }, throwOnError: true })
      body = homeMarkdown(data.items ?? [], locale, site)
    }
  } catch (error) {
    if ((error as { statusCode?: number })?.statusCode) throw error
    throw notFound()
  }

  setHeader(event, 'vary', 'Accept')
  setHeader(event, 'content-type', 'text/markdown; charset=utf-8')
  setHeader(event, 'cache-control', 'public, max-age=300')
  return send(event, body)
})
