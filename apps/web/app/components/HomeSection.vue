<script setup lang="ts">
import type { StorySummary } from '~/client'

const props = defineProps<{
  title: string
  hint?: string
  stories: StorySummary[]
  /** Shown when the section rests on fög ratings, so the basis is visible. */
  ratedNewsrooms?: number | null
  layout?: 'grid' | 'list'
  to?: string
}>()

const layout = computed(() => props.layout ?? 'grid')
</script>

<template>
  <section
    v-if="stories.length"
    class="space-y-4"
  >
    <header class="flex items-end justify-between gap-4">
      <div class="space-y-1">
        <h2 class="text-2xl font-bold tracking-tight">
          {{ title }}
        </h2>
        <p
          v-if="hint"
          class="text-sm text-muted max-w-xl"
        >
          {{ hint }}
        </p>
      </div>
      <UButton
        v-if="to"
        :to="to"
        variant="link"
        color="neutral"
        trailing-icon="i-lucide-arrow-right"
      >
        {{ $t('home.seeAll') }}
      </UButton>
    </header>

    <div
      :class="layout === 'grid'
        ? 'grid gap-6 sm:grid-cols-2 lg:grid-cols-4 items-stretch'
        : 'divide-y divide-default'"
    >
      <StoryTile
        v-for="story in stories"
        :key="story.id"
        :story="story"
        :variant="layout === 'grid' ? 'card' : 'row'"
        :class="layout === 'list' ? 'py-3' : ''"
      />
    </div>
  </section>
</template>
