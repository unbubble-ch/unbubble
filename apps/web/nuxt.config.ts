// https://nuxt.com/docs/api/configuration/nuxt-config
export default defineNuxtConfig({
  modules: [
    '@nuxt/eslint',
    '@nuxt/ui',
    '@nuxtjs/i18n',
    '@pinia/nuxt',
    '@pinia/colada-nuxt'
  ],

  devtools: { enabled: true },

  css: ['~/assets/css/main.css'],

  /*
   * Light only. The reference design is a single visual language built on a
   * deep green accent over warm off-white, and a dark variant would be a
   * second design rather than an inversion of this one. Also removes a whole
   * class of contrast bugs in the coverage bars, whose four segments have to
   * stay distinguishable from each other and from their ground.
   */
  colorMode: {
    preference: 'light',
    fallback: 'light'
  },

  runtimeConfig: {
    // Used during SSR: the server talks to the API over the Compose network,
    // never back out through Caddy.
    apiInternalBase: 'http://localhost:8000',
    public: {
      apiBase: '/api'
    }
  },

  // Feed and story pages are the SEO-critical routes: rendered on the server
  // and revalidated at roughly the pipeline's cadence (CLAUDE.md 5).
  // The bare `/` redirect is handled by @nuxtjs/i18n's prefix strategy.
  routeRules: {
    '/de': { swr: 300 },
    '/fr': { swr: 300 },
    '/it': { swr: 300 },
    '/de/story/**': { swr: 300 },
    '/fr/story/**': { swr: 300 },
    '/it/story/**': { swr: 300 },
    '/de/outlet/**': { swr: 3600 },
    '/fr/outlet/**': { swr: 3600 },
    '/it/outlet/**': { swr: 3600 }
  },

  compatibilityDate: '2026-06-30',

  eslint: {
    config: {
      stylistic: {
        commaDangle: 'never',
        braceStyle: '1tbs'
      }
    }
  },

  /*
   * Fonts are self-hosted by @nuxt/fonts rather than pulled from Google. For a
   * product whose pitch is that data stays in Switzerland, sending every
   * visitor's IP to a font CDN would undercut the argument, and it is a
   * needless nDSG exposure.
   */
  fonts: {
    families: [{ name: 'Manrope', provider: 'google', weights: [400, 500, 600, 700, 800] }]
  },

  // Trilingual by construction (CLAUDE.md 8.1). Prefix routing means every
  // story has three canonical URLs, and hreflang links them together.
  i18n: {
    strategy: 'prefix',
    defaultLocale: 'de',
    locales: [
      { code: 'de', language: 'de-CH', name: 'Deutsch', file: 'de.json' },
      { code: 'fr', language: 'fr-CH', name: 'Français', file: 'fr.json' },
      { code: 'it', language: 'it-CH', name: 'Italiano', file: 'it.json' }
    ],
    // The switcher must land on the same page in the other language, so
    // routes are never redirected away from the user's explicit choice.
    detectBrowserLanguage: {
      useCookie: true,
      cookieKey: 'unbubble_lang',
      redirectOn: 'root',
      alwaysRedirect: false
    }
  }
})
