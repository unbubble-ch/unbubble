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
  // Preserve Pinia Colada's branded key type: only the transport-only member
  // changed, while its operation-specific data/error tags remain the same.
  return { ...options, key } as unknown as T
}
