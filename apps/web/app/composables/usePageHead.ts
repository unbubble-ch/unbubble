/**
 * The head of a page whose title and description come from one API query:
 * a story, an outlet, a publisher.
 *
 * On the server the head is written as plain strings once the query has
 * settled, never as getters that read the query later. Nuxt resolves the head
 * after `app:rendered`, and by then @pinia/colada-nuxt has serialised the query
 * cache into the payload and cleared it. Computeds created during server
 * rendering skip Vue's dirty check and re-run whenever anything reactive has
 * changed since their last read, so a getter evaluated at that point can
 * rebuild the query's entry from the emptied cache and read a fresh, pending
 * one. Whether that happened depended on whether some unrelated reactive write
 * had landed in between: the outlet page shipped "Wird geladen …" as its title
 * while its `<h1>` said "Blick", and the publisher page, with the same code,
 * was right.
 *
 * What the server can produce is therefore only one of three things: the
 * page's own head; nothing, when the slug is unknown and `useNotFound` answers
 * 404; or, when the API failed, an error title with `noindex` and a 503, so a
 * crawler retries rather than indexing an error box under the page's URL. A
 * query that settled with neither data nor an error is a broken assumption and
 * fails the render instead of shipping a placeholder.
 *
 * In the browser the same builder runs reactively, which is what client-side
 * navigation between two stories needs.
 */
export interface PageHead {
  /** Flat SEO meta: `title`, `description`, `ogTitle`, ... as plain values. */
  seo: PageSeo
  /** Structured data, emitted as one `application/ld+json` script. */
  jsonLd?: object | null
}

export type PageSeo = Parameters<typeof useSeoMeta>[0] & { title: string, description: string }

export function usePageHead<T>(
  query: { data: Ref<T | null | undefined>, error: Ref<unknown>, refresh: () => Promise<unknown> },
  build: (value: T) => PageHead
) {
  const { t } = useI18n()
  const seo = useSeoMeta({})
  const script = useHead({})

  const apply = (head: PageHead) => {
    seo.patch(head.seo)
    script.patch({
      script: head.jsonLd ? [{ type: 'application/ld+json', innerHTML: JSON.stringify(head.jsonLd) }] : []
    })
  }

  if (import.meta.server) {
    const event = useRequestEvent()
    onServerPrefetch(async () => {
      // Deduplicated against the query the page already runs.
      await query.refresh().catch(() => undefined)
      const value = query.data.value
      if (value != null) {
        apply(build(value))
        return
      }
      if (queryStatus(query.error.value) === 404) return
      if (query.error.value != null) {
        // Also what keeps it out of the SWR cache, which stores nothing at 400
        // or above: a 200 would have served the error box for five minutes
        // after the API recovered.
        if (event) setResponseStatus(event, 503)
        seo.patch({ title: t('common.error'), robots: 'noindex' })
        return
      }
      throw createError({ statusCode: 500, statusMessage: 'Page data missing when its head was written' })
    })
    return
  }

  const head = computed(() => (query.data.value != null ? build(query.data.value) : null))
  watch([head, query.error], ([value, error]) => {
    if (value) apply(value)
    else seo.patch({ title: t(error != null ? 'common.error' : 'common.loading') })
  }, { immediate: true })
}
