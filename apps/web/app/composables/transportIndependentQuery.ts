/**
 * Turn a thrown value into something the SSR payload can carry.
 *
 * `ssrCatchError` keeps a failed query as state rather than a crash, and
 * @pinia/colada-nuxt then serializes that state -- error included, as index 1
 * of every cache entry -- into `payload.pinia_colada`. devalue refuses class
 * instances, so one thrown `Error` failed the whole render with "Cannot
 * stringify arbitrary non-POJOs": every data-driven route answered 500 while
 * the API was unreachable, the feed and story pages included, where the
 * intended behaviour is the page's own inline error box.
 *
 * The API's own errors already arrive as plain objects carrying `statusCode`
 * (`plugins/api.client-config.ts`), which is why a 404 always behaved. But
 * that interceptor only runs when there *is* a response: a refused
 * connection, an unresolved host or a timeout throws a `TypeError` from fetch
 * itself and never reaches it. So the normalisation belongs here, on the one
 * seam every query already passes through.
 *
 * 503, not 500: the API is unreachable rather than broken, and it keeps the
 * value away from the only status the pages branch on (`useNotFound` acts on
 * 404 alone, so everything else renders the error box).
 */
function serializableError(cause: unknown): unknown {
  if (cause instanceof Error) {
    return { detail: cause.message, name: cause.name, statusCode: 503 }
  }
  // Already a plain object from the client's error interceptor, or a bare
  // primitive that devalue can carry as-is.
  return typeof cause === 'object' && cause !== null
    ? cause
    : { detail: String(cause), statusCode: 503 }
}

/**
 * Make generated API query keys independent of the transport address.
 *
 * SSR reaches the API as `http://api:8000`; the browser reaches the same API
 * as `/api`. Hey API includes that base URL in its generated Pinia Colada key,
 * which otherwise turns one logical query into two cache entries during
 * hydration. The query function still uses the environment-specific client
 * configuration; only the cache identity drops that implementation detail.
 */
export function transportIndependentQuery<T extends { key: readonly unknown[] }>(options: T): T {
  const key = [...options.key]
  const first = key[0]
  if (typeof first === 'object' && first !== null && !Array.isArray(first)) {
    const { baseUrl: _transport, ...request } = first as Record<string, unknown>
    key[0] = request
  }

  // Still rejects, so the query is still recorded as failed -- only the value
  // it rejects with changes, to one the payload can hold.
  const source = options as unknown as { query: (context: unknown) => Promise<unknown> }
  const query = (context: unknown) =>
    source.query(context).catch((cause: unknown) => {
      throw serializableError(cause)
    })

  // Preserve Pinia Colada's branded key type: only the transport-only member
  // changed, while its operation-specific data/error tags remain the same.
  return { ...options, key, query } as unknown as T
}
