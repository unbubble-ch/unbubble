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
  titleTemplate: title => (title ? `${title} · perspekt` : 'perspekt'),
  description: () => t('site.description')
})

const nav = computed(() => [
  { label: t('nav.feed'), to: localePath('/') },
  { label: t('nav.outlets'), to: localePath('/outlet') },
  { label: t('nav.methodology'), to: localePath('/methodik') }
])
</script>

<template>
  <UApp>
    <UHeader>
      <template #title>
        <NuxtLink
          :to="localePath('/')"
          class="font-semibold tracking-tight text-lg"
        >
          perspekt<span class="text-primary">.ch</span>
        </NuxtLink>
      </template>

      <UNavigationMenu :items="nav" />

      <template #right>
        <UColorModeButton />
        <!-- The switcher preserves the current page: same story, other
             language. That is the whole point of language-neutral slugs. -->
        <USelectMenu
          :model-value="locale"
          :items="locales.map(l => ({ label: l.name, value: l.code }))"
          value-key="value"
          :aria-label="$t('nav.language')"
          class="w-36"
          @update:model-value="(code: LocaleCode) => navigateTo(switchLocalePath(code))"
        />
      </template>
    </UHeader>

    <UMain>
      <NuxtPage />
    </UMain>

    <UFooter>
      <template #left>
        <p class="text-sm text-muted">
          © {{ new Date().getFullYear() }} perspekt · {{ $t('site.tagline') }}
        </p>
      </template>
      <template #right>
        <UButton
          variant="link"
          color="neutral"
          :to="localePath('/methodik')"
        >
          {{ $t('nav.methodology') }}
        </UButton>
        <UButton
          variant="link"
          color="neutral"
          :to="localePath('/impressum')"
        >
          {{ $t('nav.imprint') }}
        </UButton>
      </template>
    </UFooter>
  </UApp>
</template>
