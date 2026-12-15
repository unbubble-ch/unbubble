<script setup lang="ts">
import { swissDateFormat, type Locale } from '#shared/domain/locales'
import { PALETTE } from '#shared/palette'
import { canonicalPath, REPO_URL } from '#shared/site'
import type { Link } from '@unhead/vue'

const { t, locale, locales } = useI18n()
const switchLocalePath = useSwitchLocalePath()

function switchLanguage(code: Locale) {
  track('language-switch', { from: locale.value, to: code })
  navigateTo(switchLocalePath(code))
}
const localePath = useLocalePath()
// `seo: false`: the module's alternates would be relative (it has no base
// URL at runtime), and a relative hreflang is one a crawler ignores. The same
// links are built below from the site's configured origin instead.
const head = useLocaleHead({ seo: false })
const route = useRoute()
const runtimeConfig = useRuntimeConfig()
// The commit this build came from, baked into the image. Shown in the footer
// because "is my change live?" was otherwise only answerable by comparing
// asset hashes on the server.
const buildSha = computed(() => String(runtimeConfig.public.buildSha || ''))
const renderedAt = useRenderedAt()

const origin = useSiteOrigin()

/**
 * Absolute canonical and hreflang links for the current page, one per locale
 * plus x-default on German (prefix routing means no language-neutral URL
 * exists). Query strings are dropped: a filter or a tab is not a page. A
 * trailing slash is dropped too; the server already redirects it away, and a
 * canonical must never name the duplicate it exists to fold.
 */
const OG_LOCALE: Record<string, string> = { de: 'de_CH', fr: 'fr_CH', it: 'it_CH' }
const canonical = computed(() => `${origin}${canonicalPath(route.path)}`)
const alternates = computed(() =>
  locales.value.map(entry => ({
    code: entry.code,
    language: entry.language ?? entry.code,
    href: `${origin}${canonicalPath(switchLocalePath(entry.code) || route.path)}`
  }))
)

const links = computed<Link[]>(() => [
  { rel: 'canonical', href: canonical.value },
  ...alternates.value.map((alt): Link => ({ rel: 'alternate', hreflang: alt.language, href: alt.href })),
  { rel: 'alternate', hreflang: 'x-default', href: alternates.value.find(alt => alt.code === 'de')?.href ?? canonical.value },
  // The serif u of the wordmark, paper on ink. The SVG is the icon; the
  // ICO and PNGs are the same drawing for browsers and home screens that
  // cannot read it. Generated from the font once; see public/favicon.svg.
  { rel: 'icon', href: '/favicon.svg', type: 'image/svg+xml' },
  { rel: 'icon', href: '/favicon.ico', sizes: '32x32' },
  { rel: 'apple-touch-icon', href: '/apple-touch-icon.png' },
  { rel: 'manifest', href: '/site.webmanifest' },
  ...((head.value.link ?? []) as Link[])
])

useHead({
  htmlAttrs: { lang: () => head.value.htmlAttrs?.lang ?? locale.value },
  link: links,
  meta: () => [
    { name: 'viewport', content: 'width=device-width, initial-scale=1' },
    { property: 'og:locale', content: OG_LOCALE[locale.value] ?? locale.value },
    ...alternates.value
      .filter(alt => alt.code !== locale.value)
      .map(alt => ({ property: 'og:locale:alternate', content: OG_LOCALE[alt.code] ?? alt.code })),
    ...(head.value.meta ?? [])
  ],
  // The script is opt-in at build time. Empty values keep local development
  // and previews analytics-free while production can use the self-hosted,
  // cookie-free Umami collector. `data-performance` adds load and
  // responsiveness timings (Core Web Vitals), which describe the page, not the
  // reader.
  script: () => runtimeConfig.public.umamiScriptUrl && runtimeConfig.public.umamiWebsiteId
    ? [{
        'src': runtimeConfig.public.umamiScriptUrl,
        'defer': true,
        'data-website-id': runtimeConfig.public.umamiWebsiteId,
        'data-performance': 'true'
      }]
    : []
})

/**
 * Site-wide defaults for the social card. Every page has a card; the story
 * page overrides these with its own (`/og/{locale}/story/{slug}.png`). The
 * default card is the wordmark and the tagline in the page's language.
 */
useSeoMeta({
  titleTemplate: title => (title ? `${title} · unbubble` : 'unbubble'),
  description: () => t('site.description'),
  ogSiteName: () => t('site.name'),
  ogType: 'website',
  ogTitle: () => t('site.name'),
  ogDescription: () => t('site.description'),
  ogUrl: canonical,
  ogImage: () => `${origin}/og/${locale.value}/site.png`,
  ogImageWidth: 1200,
  ogImageHeight: 630,
  twitterCard: 'summary_large_image',
  // The browser chrome reads this before any CSS exists, so it cannot be a token.
  themeColor: PALETTE.ink
})

const nav = computed(() => [
  { label: t('nav.feed'), to: localePath('/') },
  { label: t('nav.outlets'), to: localePath('/outlet') },
  { label: t('nav.balance'), to: localePath('/balance') },
  { label: t('nav.methodology'), to: localePath('/methodik') },
  { label: t('nav.ai'), to: localePath('/ai') }
])

/**
 * The front page carries a newspaper masthead: the wordmark centred with the
 * tagline beneath it. Every other page shows the same wordmark small and on
 * the left, so the masthead reads as the front page's and not as chrome that
 * follows the reader around (design study, decision 6).
 */
const isHome = computed(() => {
  const name = String(route.name ?? '')
  return name === 'index' || name.startsWith('index___')
})

const today = computed(() =>
  swissDateFormat(locale.value, {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    year: 'numeric'
  }).format(new Date(renderedAt.value))
)

const year = computed(() => new Date(renderedAt.value).getFullYear())

// Read marks live in the reader's browser and load themselves after mount, so
// the server-rendered page never depends on them. Claimed here at the root on
// purpose: the shared store binds its deferred first read to whichever
// component asks for it first, and the root is the one component guaranteed to
// be mounted before any tile that renders a mark.
useReadMarks()
</script>

<template>
  <UApp>
    <!-- The region maps' geometry, once per page; see RegionMapShapes. -->
    <RegionMapShapes />
    <div class="min-h-screen bg-paper">
      <div class="mx-auto max-w-[1160px] px-5 sm:px-8">
        <!-- Masthead. The wordmark is the one place the serif is used for
             something that is not a headline: the name of the paper is the
             one thing here that unbubble wrote itself. -->
        <header
          v-if="isHome"
          class="grid grid-cols-1 items-end gap-3 border-b border-rule-strong pt-6 pb-4 sm:grid-cols-[1fr_auto_1fr]"
        >
          <p class="hidden text-xs text-muted sm:block">
            {{ today }}
          </p>
          <NuxtLink
            :to="localePath('/')"
            class="text-center"
          >
            <span class="headline block text-4xl tracking-[-0.02em] sm:text-5xl">unbubble</span>
            <span class="eyebrow mt-2 block">{{ $t('site.tagline') }}</span>
          </NuxtLink>
          <LanguageSwitch
            :locale="locale"
            :locales="locales.map(l => ({ label: l.name ?? l.code, value: l.code as Locale }))"
            class="justify-self-end"
            @change="switchLanguage"
          />
        </header>
        <header
          v-else
          class="flex items-center justify-between gap-6 border-b border-rule-strong py-4"
        >
          <NuxtLink
            :to="localePath('/')"
            class="headline text-2xl tracking-[-0.02em]"
          >
            unbubble
          </NuxtLink>
          <LanguageSwitch
            :locale="locale"
            :locales="locales.map(l => ({ label: l.name ?? l.code, value: l.code as Locale }))"
            @change="switchLanguage"
          />
        </header>

        <nav
          class="flex items-center gap-6 overflow-x-auto border-b border-default py-2.5 text-sm font-medium [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
          :aria-label="$t('nav.feed')"
        >
          <NuxtLink
            v-for="item in nav"
            :key="item.to"
            :to="item.to"
            class="whitespace-nowrap text-muted transition-colors hover:text-default"
            active-class="!text-default shadow-[inset_0_-2px_0_var(--color-ink-950)] pb-2.5 -mb-2.5"
          >
            {{ item.label }}
          </NuxtLink>
        </nav>

        <main class="pb-20">
          <NuxtPage />
        </main>

        <!-- Footer: a strong rule, three short columns, the colophon. -->
        <footer class="border-t border-rule-strong pt-8 pb-10">
          <div class="grid grid-cols-1 gap-8 md:grid-cols-[1.4fr_1fr_1fr]">
            <div class="space-y-2">
              <p class="headline text-xl">
                unbubble
              </p>
              <p class="max-w-sm text-sm leading-relaxed text-muted">
                {{ $t('site.description') }}
              </p>
            </div>
            <div class="space-y-2">
              <p class="eyebrow">
                {{ $t('nav.feed') }}
              </p>
              <NuxtLink
                :to="localePath('/')"
                class="block text-sm text-default hover:underline"
              >
                {{ $t('home.latest') }}
              </NuxtLink>
              <NuxtLink
                :to="localePath('/archiv')"
                class="block text-sm text-default hover:underline"
              >
                {{ $t('nav.archive') }}
              </NuxtLink>
              <NuxtLink
                :to="localePath('/outlet')"
                class="block text-sm text-default hover:underline"
              >
                {{ $t('nav.outlets') }}
              </NuxtLink>
              <NuxtLink
                :to="localePath('/balance')"
                class="block text-sm text-default hover:underline"
              >
                {{ $t('nav.balance') }}
              </NuxtLink>
              <NuxtLink
                :to="localePath('/statistik')"
                class="block text-sm text-default hover:underline"
              >
                {{ $t('nav.statistics') }}
              </NuxtLink>
            </div>
            <div class="space-y-2">
              <p class="eyebrow">
                {{ $t('nav.methodology') }}
              </p>
              <NuxtLink
                :to="localePath('/about')"
                class="block text-sm text-default hover:underline"
              >
                {{ $t('nav.about') }}
              </NuxtLink>
              <NuxtLink
                :to="localePath('/methodik')"
                class="block text-sm text-default hover:underline"
              >
                {{ $t('nav.methodology') }}
              </NuxtLink>
              <NuxtLink
                :to="localePath('/ai')"
                class="block text-sm text-default hover:underline"
              >
                {{ $t('nav.ai') }}
              </NuxtLink>
              <NuxtLink
                :to="localePath('/impressum')"
                class="block text-sm text-default hover:underline"
              >
                {{ $t('nav.imprint') }}
              </NuxtLink>
              <a
                :href="REPO_URL"
                target="_blank"
                rel="noopener noreferrer"
                class="block text-sm text-default hover:underline"
              >
                {{ $t('nav.source') }}
              </a>
            </div>
          </div>
          <p class="mt-8 border-t border-default pt-4 text-xs text-muted">
            © {{ year }} unbubble · {{ $t('site.tagline') }}
            <span
              v-if="buildSha"
              class="text-dimmed"
            > · <a
              :href="`${REPO_URL}/commit/${buildSha}`"
              target="_blank"
              rel="noopener noreferrer"
              class="hover:underline"
            ><code class="font-mono">{{ buildSha.slice(0, 7) }}</code></a></span>
          </p>
        </footer>
      </div>
    </div>
  </UApp>
</template>
