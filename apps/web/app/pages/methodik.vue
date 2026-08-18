<script setup lang="ts">
const { t } = useI18n()
useSeoMeta({ title: () => t('methodology.title') })
</script>

<template>
  <UContainer class="py-10 max-w-3xl space-y-6">
    <h1 class="text-3xl font-bold tracking-tight">
      {{ $t('methodology.title') }}
    </h1>
    <p class="text-muted">
      {{ $t('methodology.intro') }}
    </p>

    <!--
      Phase 4 fills this in, in all three languages. It must cover, at minimum:
        * the fög scale, what it measured, and which titles it did not measure
        * the newsroom gate: why 3 newsrooms, and how syndication is collapsed
        * exactly what the AI does (compare framing) and does not do (judge,
          retell the news, or replace the original article)
        * the retention policy on full text
      This page is the credibility surface. Do not ship it as filler.
    -->
    <UAlert
      color="neutral"
      variant="subtle"
      title="Phase 4"
      description="Methodology content is written in Phase 4, in DE/FR/IT."
    />
  </UContainer>
</template>
