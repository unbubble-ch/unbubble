<script setup lang="ts">
type LocaleCode = 'de' | 'fr' | 'it'

const { t, locale, locales } = useI18n()
const switchLocalePath = useSwitchLocalePath()
const localePath = useLocalePath()
const head = useLocaleHead()
const route = useRoute()
const runtimeConfig = useRuntimeConfig()

useHead({
  htmlAttrs: { lang: () => head.value.htmlAttrs?.lang ?? locale.value },
  link: () => head.value.link,
  meta: () => [
    { name: 'viewport', content: 'width=device-width, initial-scale=1' },
    ...(head.value.meta ?? [])
  ],
  // The script is opt-in at build time. Empty values keep local development
  // and previews analytics-free while production can use the self-hosted,
  // cookie-free Umami collector.
  script: () => runtimeConfig.public.umamiScriptUrl && runtimeConfig.public.umamiWebsiteId
    ? [{
        'src': runtimeConfig.public.umamiScriptUrl,
        'defer': true,
        'data-website-id': runtimeConfig.public.umamiWebsiteId
      }]
    : []
})

useSeoMeta({
  titleTemplate: title => (title ? `${title} · unbubble` : 'unbubble'),
  description: () => t('site.description')
})

const nav = computed(() => [
  { label: t('nav.feed'), to: localePath('/') },
  { label: t('nav.outlets'), to: localePath('/outlet') },
  { label: t('nav.balance'), to: localePath('/balance') },
  { label: t('nav.methodology'), to: localePath('/methodik') }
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
  new Intl.DateTimeFormat(locale.value === 'de' ? 'de-CH' : locale.value === 'fr' ? 'fr-CH' : 'it-CH', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    year: 'numeric'
  }).format(new Date())
)

const year = new Date().getFullYear()

// Read marks live in the reader's browser; they load after mount so the
// server-rendered page never depends on them.
const readMarks = useReadMarks()
onMounted(() => readMarks.load())
</script>

<template>
  <UApp>
    <div class="min-h-screen bg-[var(--color-paper)]">
      <div class="mx-auto max-w-[1160px] px-5 sm:px-8">
        <!-- Masthead. The wordmark is the one place the serif is used for
             something that is not a headline: the name of the paper is the
             one thing here that unbubble wrote itself. -->
        <header
          v-if="isHome"
          class="grid grid-cols-1 items-end gap-3 border-b border-[var(--color-rule-strong)] pt-6 pb-4 sm:grid-cols-[1fr_auto_1fr]"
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
            :locales="locales.map(l => ({ label: l.name ?? l.code, value: l.code as LocaleCode }))"
            class="justify-self-end"
            @change="(code: LocaleCode) => navigateTo(switchLocalePath(code))"
          />
        </header>
        <header
          v-else
          class="flex items-center justify-between gap-6 border-b border-[var(--color-rule-strong)] py-4"
        >
          <NuxtLink
            :to="localePath('/')"
            class="headline text-2xl tracking-[-0.02em]"
          >
            unbubble
          </NuxtLink>
          <LanguageSwitch
            :locale="locale"
            :locales="locales.map(l => ({ label: l.name ?? l.code, value: l.code as LocaleCode }))"
            @change="(code: LocaleCode) => navigateTo(switchLocalePath(code))"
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
        <footer class="border-t border-[var(--color-rule-strong)] pt-8 pb-10">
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
            </div>
            <div class="space-y-2">
              <p class="eyebrow">
                {{ $t('nav.methodology') }}
              </p>
              <NuxtLink
                :to="localePath('/methodik')"
                class="block text-sm text-default hover:underline"
              >
                {{ $t('nav.methodology') }}
              </NuxtLink>
              <NuxtLink
                :to="localePath('/impressum')"
                class="block text-sm text-default hover:underline"
              >
                {{ $t('nav.imprint') }}
              </NuxtLink>
            </div>
          </div>
          <p class="mt-8 border-t border-default pt-4 text-xs text-muted">
            © {{ year }} unbubble · {{ $t('site.tagline') }}
          </p>
        </footer>
      </div>
    </div>
  </UApp>
</template>
