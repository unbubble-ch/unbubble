/**
 * Turn a query's 404 into the page's 404.
 *
 * Pinia Colada keeps a failed query as state (`ssrCatchError`), so a story,
 * outlet or publisher slug the API does not know would otherwise render the
 * page's inline error box with a 200 -- or, before that option, a generic 500.
 * Neither is what a crawler or a reader should get for a URL that does not
 * exist.
 *
 * Two paths, because Vue runs no watchers during server rendering: on the
 * server the query is awaited inside `onServerPrefetch` and a 404 is thrown,
 * which Nuxt renders as its error page with the right status; in the browser
 * a watcher does the same through `showError` when the client navigates to a
 * missing slug.
 */
/** The HTTP status a failed query carries, whichever name the error uses. */
export function queryStatus(value: unknown): number | undefined {
  return (value as { statusCode?: number } | null)?.statusCode ?? (value as { status?: number } | null)?.status
}

export function useNotFound(
  error: Ref<unknown>,
  refresh: () => Promise<unknown>,
  statusMessage: string
) {
  if (import.meta.server) {
    onServerPrefetch(async () => {
      // The refresh is deduplicated against the query the page already runs.
      await refresh().catch(() => undefined)
      if (queryStatus(error.value) === 404) {
        // Not `fatal`: a 404 is an expected outcome, and Nuxt would otherwise
        // log every unknown slug a crawler tries as a fatal request error.
        throw createError({ statusCode: 404, statusMessage })
      }
    })
    return
  }
  watch(error, (value) => {
    if (queryStatus(value) === 404) showError(createError({ statusCode: 404, statusMessage, fatal: true }))
  }, { immediate: true })
}
