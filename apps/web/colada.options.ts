import type { PiniaColadaOptions } from '@pinia/colada'

/**
 * Query defaults for the whole app (read by @pinia/colada-nuxt).
 *
 * Pages arrive server-rendered with their data in the payload. Stories change
 * at the pipeline's cadence -- every half hour at most -- so data that was
 * rendered a few minutes ago is not stale, and a refetch the moment the page
 * hydrates buys nothing but a second round trip and a loading state
 * (docs/ARCHITECTURE.md 5: staleTime tuned to pipeline cadence, 5-15 min). Matches the
 * SWR window on the routes in nuxt.config.ts.
 */
export default {
  queryOptions: {
    staleTime: 5 * 60 * 1000,
    refetchOnWindowFocus: false,
    // A failed query is state, not a crash: without this a 404 from the API
    // during SSR surfaced as a generic 500 page. The pages decide what an
    // error means (a missing story is a 404, see `useNotFound`).
    ssrCatchError: true
  }
} satisfies PiniaColadaOptions
