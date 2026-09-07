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

  // The generated client throws the parsed error *body* -- `{ detail: "Story
  // not found" }` -- which carries no status, so a page could not tell a
  // missing slug from a broken API. The HTTP status rides along on the
  // thrown object as `statusCode`, the name Nuxt's own errors use.
  client.interceptors.error.use((error, response) => {
    const body = typeof error === 'object' && error !== null ? error : { detail: error }
    return Object.assign(body, { statusCode: response?.status ?? 500 })
  })
})
