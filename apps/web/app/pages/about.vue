<script setup lang="ts">
/**
 * About unbubble: the welcome film, and in a few sentences what the site is
 * and what it is for. Linked only from the footer. The page exists for the
 * film, which otherwise only opens over the front page for a reader who
 * arrives with `?video`, and for search engines, which find the site's
 * purpose stated here in plain words in all three languages.
 *
 * Laid out like the imprint: a heading, a lede, then rubrics.
 */
import { REPO_URL } from '#shared/site'

const { t, tm, rt } = useI18n()
const localePath = useLocalePath()

useSeoMeta({
  title: () => t('about.title'),
  description: () => t('about.intro'),
  ogTitle: () => t('about.title'),
  ogDescription: () => t('about.intro')
})

interface Section { h: string, p: string[] }
const sections = computed<Section[]>(() =>
  (tm('about.sections') as unknown[]).map((raw) => {
    const section = raw as { h: unknown, p: unknown[] }
    return { h: rt(section.h as string), p: (section.p ?? []).map(paragraph => rt(paragraph as string)) }
  })
)
</script>

<template>
  <UContainer class="max-w-3xl space-y-10 py-10">
    <header class="space-y-3">
      <h1 class="headline text-3xl sm:text-4xl">
        {{ $t('about.title') }}
      </h1>
      <p class="text-lg text-muted">
        {{ $t('about.intro') }}
      </p>
    </header>

    <WelcomeFilm />

    <section
      v-for="section in sections"
      :key="section.h"
      class="section-bar space-y-4 pt-3"
    >
      <h2 class="section-tag">
        {{ section.h }}
      </h2>
      <p
        v-for="(paragraph, n) in section.p"
        :key="n"
        class="leading-relaxed text-default"
      >
        {{ paragraph }}
      </p>
    </section>

    <i18n-t
      keypath="about.more"
      tag="p"
      class="leading-relaxed text-muted"
      scope="global"
    >
      <template #methodology>
        <NuxtLink
          :to="localePath('/methodik')"
          class="underline decoration-hairline underline-offset-2 hover:decoration-current"
        >{{ $t('nav.methodology') }}</NuxtLink>
      </template>
      <template #ai>
        <NuxtLink
          :to="localePath('/ai')"
          class="underline decoration-hairline underline-offset-2 hover:decoration-current"
        >{{ $t('nav.ai') }}</NuxtLink>
      </template>
      <template #github>
        <a
          :href="REPO_URL"
          target="_blank"
          rel="noopener noreferrer"
          class="underline decoration-hairline underline-offset-2 hover:decoration-current"
        >GitHub</a>
      </template>
    </i18n-t>
  </UContainer>
</template>
