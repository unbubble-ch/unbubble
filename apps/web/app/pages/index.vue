<script setup lang="ts">
import { listStoriesQuery } from '~/client/@pinia/colada.gen'

const { t, locale } = useI18n()

// SSR on this route is SEO-critical, so it is the first place to check that
// Pinia Colada hydrates correctly (CLAUDE.md 10.3). If it does not, the
// documented fallback is useAsyncData with the hey-api SDK directly -- both
// consume the same generated client, so it is a per-route swap.
const { data, isLoading, error, refresh } = useQuery(
  () => listStoriesQuery({ query: { lang: locale.value, limit: 20 } })
)

useSeoMeta({ title: () => t('feed.title'), description: () => t('site.description') })
</script>

<template>
  <UContainer class="py-10 space-y-8">
    <header class="space-y-2">
      <h1 class="text-3xl font-bold tracking-tight">
        {{ $t('feed.title') }}
      </h1>
      <!-- The default feed is the whole country. That is the product thesis,
           not an oversight; the language filter is opt-in. -->
      <p class="text-muted max-w-2xl">
        {{ $t('feed.subtitle') }}
      </p>
    </header>

    <UAlert
      v-if="error"
      color="error"
      variant="subtle"
      :title="$t('common.error')"
      :actions="[{ label: $t('common.retry'), onClick: () => refresh() }]"
    />

    <div
      v-else-if="isLoading"
      class="space-y-4"
    >
      <USkeleton
        v-for="n in 4"
        :key="n"
        class="h-28 w-full"
      />
    </div>

    <p
      v-else-if="!data?.items.length"
      class="text-muted"
    >
      {{ $t('feed.empty') }}
    </p>

    <div
      v-else
      class="grid gap-4"
    >
      <StoryCard
        v-for="story in data.items"
        :key="story.id"
        :story="story"
      />
    </div>
  </UContainer>
</template>
