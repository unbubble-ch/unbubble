<script setup lang="ts">
/**
 * The credibility surface (CLAUDE.md 8.3). It exists to answer, in the
 * reader's own language, "who are you to call NZZ right-leaning" — the answer
 * being that we do not, the study does, and here is which study.
 */
const { t, tm, rt } = useI18n()

interface Section { h: string, p: string[] }

const sections = computed<Section[]>(() =>
  (tm('methodology.sections') as unknown[]).map((raw) => {
    const section = raw as { h: unknown, p: unknown[] }
    return {
      h: rt(section.h as string),
      p: (section.p ?? []).map(paragraph => rt(paragraph as string))
    }
  })
)

useSeoMeta({
  title: () => t('methodology.title'),
  description: () => t('methodology.intro')
})
</script>

<template>
  <UContainer class="py-10 max-w-3xl space-y-10">
    <header class="space-y-3">
      <h1 class="text-3xl font-bold tracking-tight">
        {{ $t('methodology.title') }}
      </h1>
      <p class="text-lg text-muted">
        {{ $t('methodology.intro') }}
      </p>
    </header>

    <section
      v-for="section in sections"
      :key="section.h"
      class="space-y-3"
    >
      <h2 class="text-xl font-semibold">
        {{ section.h }}
      </h2>
      <p
        v-for="(paragraph, index) in section.p"
        :key="index"
        class="leading-relaxed text-default"
      >
        {{ paragraph }}
      </p>
    </section>
  </UContainer>
</template>
