import { cpSync, existsSync, mkdirSync } from 'node:fs'
import { createRequire } from 'node:module'
import { dirname, join } from 'node:path'

// https://nuxt.com/docs/api/configuration/nuxt-config
export default defineNuxtConfig({
  modules: [
    '@nuxt/eslint',
    '@nuxt/ui',
    '@nuxtjs/i18n',
    '@pinia/nuxt',
    '@pinia/colada-nuxt'
  ],

  // Feed and story pages are the SEO-critical routes: rendered on the server
  // and revalidated at roughly the pipeline's cadence (docs/ARCHITECTURE.md 5).
  // The bare `/` redirect is handled by @nuxtjs/i18n's prefix strategy.
  //
  // Production only. In `nuxt dev` the SWR cache lives in `.nuxt/cache/nitro`
  // and survives restarts, so a page kept serving markup from before a
  // component was renamed -- five minutes of "my change did not take".
  $production: {
    routeRules: {
      '/de': { swr: 300 },
      '/fr': { swr: 300 },
      '/it': { swr: 300 },
      '/de/story/**': { swr: 300 },
      '/fr/story/**': { swr: 300 },
      '/it/story/**': { swr: 300 },
      '/de/outlet/**': { swr: 3600 },
      '/fr/outlet/**': { swr: 3600 },
      '/it/outlet/**': { swr: 3600 },
      // An hour, because that is how often its counts are taken
      // (`methodology_report_refresh`, :50 every hour) and the page prints the
      // time they were taken. Uncached, every view re-rendered the paper and
      // its two figures from scratch, about 1.3 s locally on 2026-10-02.
      '/de/methodik': { swr: 3600 },
      '/fr/methodik': { swr: 3600 },
      '/it/methodik': { swr: 3600 },
      // Half an hour, the pipeline's cadence: the archive changes only when a
      // run publishes a story, which adds a row to today's day, a count to
      // its month and to the overview. A past day changes only by a late
      // merge. Uncached, the busiest day rendered 69 rows on every view.
      '/de/archiv': { swr: 1800 },
      '/fr/archiv': { swr: 1800 },
      '/it/archiv': { swr: 1800 },
      '/de/archiv/**': { swr: 1800 },
      '/fr/archiv/**': { swr: 1800 },
      '/it/archiv/**': { swr: 1800 }
    }
  },

  /*
   * Components are grouped by the part of the product they belong to -- story,
   * home, methodology, balance, outlet, instruments, ui -- while keeping the
   * flat names they are used by. Without `pathPrefix: false` Nuxt would derive
   * `<StoryStoryInsight>` and `<InstrumentsLeanDots>` from the folder, which
   * makes the directory a naming decision rather than a filing one; the folder
   * says where a component is maintained, and the tag says what it is.
   */
  components: [{ path: '~/components', pathPrefix: false }],

  devtools: { enabled: true },

  css: ['~/assets/css/main.css'],

  /*
   * Light only. The design is ink on paper with one highlighter accent (design
   * study 2026-08-28); a dark variant is a second design rather than an
   * inversion, and the marker's contrast rules are tuned for paper.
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
      apiBase: '/api',
      // The public origin every absolute URL is built from (canonical,
      // hreflang, og:url, og:image, JSON-LD, sitemap), as
      // NUXT_PUBLIC_SITE_URL. Required in production; why it cannot come from
      // the request is in `shared/site.ts`.
      siteUrl: '',
      // The Impressum's operator block (owner, 2026-09-07: the entity behind
      // souverana.ch). Overridable per deployment as NUXT_PUBLIC_OPERATOR_*;
      // address lines are joined with `|`.
      operatorName: 'LatentSpace Labs GmbH',
      operatorAddress: 'Hirschgartnerweg 18|8057 Zürich|Schweiz',
      operatorPerson: 'Joel Barmettler',
      operatorUid: 'CHE-170.986.632',
      operatorRegister: 'CH-020-4092420-2',
      operatorEmail: 'kontakt@souverana.ch',
      umamiScriptUrl: '',
      umamiWebsiteId: '',
      // Umami's public share link for the full overview, linked from
      // /statistik. Empty hides the link.
      analyticsShareUrl: '',
      // Set from the image's GIT_SHA build arg (apps/web/Dockerfile). Empty
      // in development, where there is no build to identify.
      buildSha: ''
    }
  },

  // Visibility prefetching fires 80+ `_payload.json` requests at once on
  // `/archiv` (and 50+ on the front page), immediately tripping Caddy's
  // 120 req/min per-IP rate limit and returning 429 on the next click/reload.
  // Prefetch on hover/focus instead.
  experimental: {
    defaults: {
      nuxtLink: {
        prefetchOn: { visibility: false, interaction: true }
      }
    }
  },

  compatibilityDate: '2026-06-30',

  hooks: {
    /*
     * satori shapes text with harfbuzz compiled to WebAssembly and reads the
     * .wasm from next to its JS at runtime. Node-file-trace follows only
     * JavaScript, so the server bundle shipped without the file and every
     * social card failed in production with ENOENT on hb.wasm (`traceInclude`
     * did not pick it up either: the package is satori's dependency, not
     * ours, and is not hoisted). Copied into place once the bundle exists.
     */
    'nitro:init'(nitro) {
      nitro.hooks.hook('compiled', () => {
        const requireFromSatori = createRequire(createRequire(import.meta.url).resolve('satori'))
        const wasm = requireFromSatori.resolve('harfbuzzjs/hb.wasm')
        const target = join(nitro.options.output.serverDir, 'node_modules/harfbuzzjs/hb.wasm')
        if (!existsSync(dirname(target))) mkdirSync(dirname(target), { recursive: true })
        cpSync(wasm, target)
      })
    }
  },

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
    families: [
      // Everything written: headlines, abstracts. A news serif with optical
      // sizes -- robust small, elegant large.
      { name: 'Newsreader', provider: 'google', weights: [400, 500, 600], styles: ['normal', 'italic'] },
      // Everything measured: meta, numbers, labels. Drawn for a newspaper
      // publisher, with tabular figures.
      { name: 'Schibsted Grotesk', provider: 'google', weights: [400, 500, 600, 700], styles: ['normal', 'italic'] }
    ]
  },

  i18n: {
    strategy: 'prefix',
    defaultLocale: 'de',
    // hreflang, canonical and og:url are built in app.vue from the configured
    // `siteUrl` (`shared/site.ts`). The module wants a build-time string here
    // regardless; this one only silences its warning, `useLocaleHead({ seo:
    // false })` keeps it from emitting links of its own.
    baseUrl: 'https://unbubble.ch',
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
  },

  // Trilingual by construction (docs/product.md 8.1). Prefix routing means every
  // story has three canonical URLs, and hreflang links them together.
  icon: {
    // Off `/api`, which Caddy owns: `handle_path /api/*` strips the prefix and
    // forwards to FastAPI, so the module's default `/api/_nuxt_icon` reached
    // the wrong service and 404'd. Only icons missing from the client bundle
    // are fetched at runtime, so the breakage was invisible until one was --
    // the share and filter controls rendered without their glyphs.
    localApiEndpoint: '/_icon'
  }
})
