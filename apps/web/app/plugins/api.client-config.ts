import { client } from '~/client/client.gen'

/**
 * Point the generated SDK at the right origin.
 *
 * On the server we talk to the API container directly over the Compose
 * network; in the browser we go through Caddy under /api on the same origin,
 * which is why production needs no CORS preflight at all.
 */
export default defineNuxtPlugin(() => {
  const config = useRuntimeConfig()
  client.setConfig({
    baseUrl: import.meta.server ? config.apiInternalBase : config.public.apiBase
  })
})
