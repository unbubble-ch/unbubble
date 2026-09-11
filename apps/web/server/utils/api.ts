import type { Client } from '~/client/client'
import { createClient, createConfig } from '~/client/client'

let cached: Client | undefined

/**
 * The generated SDK, pointed at the API container.
 *
 * Nitro routes used to call the API with `$fetch('/stories', { baseURL })` and
 * hand-written row interfaces beside it. That is a second, untyped copy of the
 * contract: it kept compiling after the API moved under `/v1`, and a field
 * renamed in a Pydantic schema would have reached these files as `undefined` at
 * runtime rather than as a type error at build time.
 *
 * The browser gets its client configured by a Nuxt plugin. Nitro has no
 * plugins, so it gets one here, and it is a separate instance on purpose: the
 * server talks to the API container directly over the Compose network, the
 * browser goes through Caddy on the same origin.
 */
export function apiClient(): Client {
  if (!cached) {
    cached = createClient(createConfig({ baseUrl: useRuntimeConfig().apiInternalBase }))
  }
  return cached
}
