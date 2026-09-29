import { isLocale, type Locale } from '#shared/domain/locales'
import { getAiReport, getBalanceReport, getMethodologyReport, getOutlet, getPublisher, getStatistics, getStory, listOutlets, listStories } from '~/client/sdk.gen'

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
const PAGE = /^\/(de|fr|it)(?:\/(story|outlet|publisher)\/([a-z0-9-]+?)|\/(outlet|balance|statistik|methodik|ai|impressum))?(\.md)?$/

interface Route { locale: Locale, kind?: string, slug?: string, page?: string, site: string }

/** The page's Markdown, dispatched on the same route shape the HTML is served under. */
async function pageMarkdown({ locale, kind, slug, page, site }: Route): Promise<string> {
  const client = apiClient()
  if (kind === 'story' && slug) {
    const { data } = await getStory({ client, path: { slug }, query: { lang: locale }, throwOnError: true })
    return storyMarkdown(data, locale, site)
  }
  if (kind === 'outlet' && slug) {
    const { data } = await getOutlet({ client, path: { slug }, throwOnError: true })
    return outletMarkdown(data, locale, site)
  }
  if (kind === 'publisher' && slug) {
    const { data } = await getPublisher({ client, path: { slug }, throwOnError: true })
    return publisherMarkdown(data, locale, site)
  }
  if (page === 'outlet') {
    const { data } = await listOutlets({ client, throwOnError: true })
    return outletsMarkdown(data, locale, site)
  }
  if (page === 'balance') {
    const { data } = await getBalanceReport({ client, query: { lang: locale }, throwOnError: true })
    return balanceMarkdown(data, locale, site)
  }
  if (page === 'statistik') {
    const { data } = await getStatistics({ client, throwOnError: true })
    return statisticsMarkdown(data, locale, site)
  }
  if (page === 'methodik') {
    const [report, outlets] = await Promise.all([
      getMethodologyReport({ client, throwOnError: true }),
      listOutlets({ client, throwOnError: true })
    ])
    return methodologyMarkdown(report.data, outlets.data, locale, site)
  }
  if (page === 'ai') {
    const { data } = await getAiReport({ client, throwOnError: true })
    return aiMarkdown(data, locale, site)
  }
  if (page === 'impressum') {
    const config = useRuntimeConfig()
    const report = await getMethodologyReport({ client, throwOnError: true }).then(r => r.data).catch(() => null)
    return imprintMarkdown({
      name: String(config.public.operatorName ?? ''),
      address: String(config.public.operatorAddress ?? '').split('|').map(s => s.trim()).filter(Boolean),
      person: String(config.public.operatorPerson ?? ''),
      uid: String(config.public.operatorUid ?? ''),
      register: String(config.public.operatorRegister ?? ''),
      email: String(config.public.operatorEmail ?? '')
    }, report, locale, site)
  }
  const { data } = await listStories({ client, query: { lang: locale, limit: 50 }, throwOnError: true })
  return homeMarkdown(data.items ?? [], locale, site)
}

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

  let body: string
  try {
    body = await pageMarkdown({ locale, kind, slug, page, site: siteOrigin(event) })
  } catch (error) {
    if ((error as { statusCode?: number })?.statusCode) throw error
    throw createError({ statusCode: 404, statusMessage: 'Not found' })
  }

  setHeader(event, 'vary', 'Accept')
  setHeader(event, 'content-type', 'text/markdown; charset=utf-8')
  setHeader(event, 'cache-control', 'public, max-age=300')
  return send(event, body)
})
