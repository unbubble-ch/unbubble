<script setup lang="ts">
type LocaleCode = 'de' | 'fr' | 'it'

const { t, locale, locales } = useI18n()
const switchLocalePath = useSwitchLocalePath()
const localePath = useLocalePath()
const head = useLocaleHead()

useHead({
  htmlAttrs: { lang: () => head.value.htmlAttrs?.lang ?? locale.value },
  link: () => head.value.link,
  meta: () => [
    { name: 'viewport', content: 'width=device-width, initial-scale=1' },
    ...(head.value.meta ?? [])
  ]
})

useSeoMeta({
  titleTemplate: title => (title ? `${title} · unbubble` : 'unbubble'),
  description: () => t('site.description')
})

const nav = computed(() => [
  { label: t('nav.feed'), to: localePath('/') },
  { label: t('nav.outlets'), to: localePath('/outlet') },
  { label: t('nav.methodology'), to: localePath('/methodik') }
])

const year = new Date().getFullYear()
</script>

<template>
  <UApp>
    <!-- The template frames everything in a white panel floating on a warm
         grey ground, rounded at the top. -->
    <div class="min-h-screen bg-[var(--color-paper)] px-0 sm:px-4 lg:px-6 pb-0 sm:pb-6">
      <div class="mx-auto max-w-[1180px]">
        <div class="bg-[var(--color-surface)] sm:rounded-t-3xl overflow-hidden">
          <header class="flex items-center justify-between gap-4 px-5 sm:px-8 py-5">
            <NuxtLink
              :to="localePath('/')"
              class="headline text-xl tracking-tight"
            >
              unbubble<span class="text-primary-600">.ch</span>
            </NuxtLink>

            <nav class="hidden md:flex items-center gap-7">
              <NuxtLink
                v-for="item in nav"
                :key="item.to"
                :to="item.to"
                class="text-sm font-medium text-muted hover:text-default transition-colors"
              >
                {{ item.label }}
              </NuxtLink>
            </nav>

            <!-- The switcher lands on the same page in the other language,
                 which is what language-neutral story slugs are for. -->
            <USelectMenu
              :model-value="locale"
              :items="locales.map(l => ({ label: l.name, value: l.code }))"
              value-key="value"
              variant="ghost"
              :aria-label="$t('nav.language')"
              class="w-32"
              @update:model-value="(code: LocaleCode) => navigateTo(switchLocalePath(code))"
            />
          </header>

          <main class="px-5 sm:px-8 pb-16">
            <NuxtPage />
          </main>
        </div>

        <!-- Deep green footer with the oversized wordmark, as in the template. -->
        <footer class="bg-pine-900 text-white sm:rounded-b-3xl overflow-hidden">
          <div class="px-5 sm:px-8 pt-12 pb-8 grid grid-cols-1 gap-10 md:grid-cols-[1.4fr_1fr_1fr]">
            <div class="space-y-3">
              <p class="headline text-2xl">
                unbubble
              </p>
              <p class="text-sm text-white/70 max-w-sm leading-relaxed">
                {{ $t('site.description') }}
              </p>
            </div>

            <div class="space-y-3">
              <p class="eyebrow text-white/50">
                {{ $t('nav.feed') }}
              </p>
              <NuxtLink
                :to="localePath('/')"
                class="block text-sm text-white/80 hover:text-white"
              >
                {{ $t('home.latest') }}
              </NuxtLink>
              <NuxtLink
                :to="localePath('/outlet')"
                class="block text-sm text-white/80 hover:text-white"
              >
                {{ $t('nav.outlets') }}
              </NuxtLink>
              <NuxtLink
                :to="localePath('/balance')"
                class="block text-sm text-white/80 hover:text-white"
              >
                {{ $t('nav.balance') }}
              </NuxtLink>
            </div>

            <div class="space-y-3">
              <p class="eyebrow text-white/50">
                {{ $t('nav.methodology') }}
              </p>
              <NuxtLink
                :to="localePath('/methodik')"
                class="block text-sm text-white/80 hover:text-white"
              >
                {{ $t('nav.methodology') }}
              </NuxtLink>
              <NuxtLink
                :to="localePath('/impressum')"
                class="block text-sm text-white/80 hover:text-white"
              >
                {{ $t('nav.imprint') }}
              </NuxtLink>
            </div>
          </div>

          <p class="px-5 sm:px-8 pb-6 text-xs text-white/50">
            © {{ year }} unbubble · {{ $t('site.tagline') }}
          </p>

          <!-- The faded oversized wordmark that closes the template. -->
          <p
            class="headline select-none text-white/5 leading-none text-[15vw] md:text-[9rem] px-5 sm:px-8 -mb-4 md:-mb-8"
            aria-hidden="true"
          >
            unbubble
          </p>
        </footer>
      </div>
    </div>
  </UApp>
</template>
