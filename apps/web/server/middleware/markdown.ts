import { dayFromParams, isoDay, monthFromParams } from '#shared/domain/archive'
import { isLocale, type Locale } from '#shared/domain/locales'
import { getAiReport, getArchiveDay, getBalanceReport, getMethodologyReport, getOutlet, getPublisher, getStatistics, getStory, listArchiveDays, listOutlets, listStories } from '~/client/sdk.gen'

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
const PAGE = /^\/(de|fr|it)(?:\/(story|outlet|publisher)\/([a-z0-9-]+?)|\/(outlet|balance|statistik|methodik|ai|about|impressum|archiv)|\/archiv\/(\d{4})\/(\d{2})(?:\/(\d{2}))?)?(\.md)?$/

interface Route {
  locale: Locale
  kind?: string
  slug?: string
  page?: string
  /** An archive month or day, as the path spells it. */
  year?: string
  month?: string
  day?: string
  site: string
}

const notFound = () => createError({ statusCode: 404, statusMessage: 'Not found' })

/**
 * An archive month or day, read as strictly as the HTML page reads it
 * (`definePageMeta` there, the same functions here), so a Markdown twin never
 * answers at an address whose page is a 404.
 */
async function archiveMarkdown({ locale, year, month, day, site }: Route): Promise<string> {
  const client = apiClient()
  if (day !== undefined) {
    const date = dayFromParams(year, month, day)
    if (!date) throw notFound()
    const { data } = await getArchiveDay({ client, path: { date: isoDay(date) }, query: { lang: locale }, throwOnError: true })
    return archiveDayMarkdown(data, locale, site)
  }
  const wanted = monthFromParams(year, month)
  if (!wanted) throw notFound()
  const { data } = await listArchiveDays({ client, throwOnError: true })
  const body = archiveMonthMarkdown(data, wanted, locale, site)
  if (body === null) throw notFound()
  return body
}

/** The page's Markdown, dispatched on the same route shape the HTML is served under. */
async function pageMarkdown(route: Route): Promise<string> {
  const { locale, kind, slug, page, site } = route
  const client = apiClient()
  if (route.year !== undefined) return archiveMarkdown(route)
  if (page === 'archiv') {
    const { data } = await listArchiveDays({ client, throwOnError: true })
    return archiveIndexMarkdown(data, locale, site)
  }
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
  if (page === 'about') return aboutMarkdown(locale, site)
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
  const [, locale, kind, slug, page, year, month, day, suffix] = match
  if (!isLocale(locale)) return

  // One URL answers in either format, so a shared cache must key on Accept or
  // it would hand the Markdown to a browser. Set before deciding, so the HTML
  // that falls through to Nuxt carries it as well, on a cache hit too: this
  // runs in front of the SWR cache on every request.
  setHeader(event, 'vary', 'Accept')

  const accept = getRequestHeader(event, 'accept') ?? ''
  // `text/markdown` must rank above `text/html`: a browser advertises
  // neither, and a client sending both wants whichever comes first.
  const wantsMarkdown = accept.includes('text/markdown') && (!accept.includes('text/html') || accept.indexOf('text/markdown') < accept.indexOf('text/html'))
  if (!suffix && !wantsMarkdown) return

  const site = siteOrigin(event)
  let body: string
  try {
    body = await pageMarkdown({ locale, kind, slug, page, year, month, day, site })
  } catch (error) {
    if ((error as { statusCode?: number })?.statusCode) throw error
    throw createError({ statusCode: 404, statusMessage: 'Not found' })
  }

  // The Markdown is a second rendering of the HTML page, not a page of its
  // own: the canonical says so, so a search engine folds the two instead of
  // ranking a duplicate. Not `noindex`, which would also turn away the agents
  // this format is for.
  const htmlPath = suffix ? path.slice(0, -suffix.length) : path
  setHeader(event, 'link', `<${site}${htmlPath}>; rel="canonical"`)
  setHeader(event, 'content-type', 'text/markdown; charset=utf-8')
  setHeader(event, 'cache-control', 'public, max-age=300')
  return send(event, body)
})
