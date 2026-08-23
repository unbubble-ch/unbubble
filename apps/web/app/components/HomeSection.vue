<script setup lang="ts">
import type { StorySummary } from '~/client'

const props = defineProps<{
  title: string
  hint?: string
  stories: StorySummary[]
  /** Shown when the section rests on fög ratings, so the basis is visible. */
  ratedNewsrooms?: number | null
  /**
   * `carousel` scrolls horizontally with arrows, `list` paginates vertically.
   * The API decides, because it is an editorial call about how a row is meant to
   * be consumed -- blind spots are scanned across, the newest list is read down.
   */
  layout?: 'carousel' | 'list'
  /** Stories placed here before the display cap, so a trimmed row says so. */
  total?: number
  to?: string
}>()

const layout = computed(() => props.layout ?? 'carousel')

/**
 * How many were left out. Shown rather than hidden: a capped row that looks
 * complete is a quiet lie about how much coverage there is, and the whole point
 * of an unbounded section list is that the page no longer pretends twelve
 * stories is all there was.
 */
const hidden = computed(() => Math.max(0, (props.total ?? props.stories.length) - props.stories.length))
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

    <StoryPager
      v-if="layout === 'list'"
      :stories="stories"
    />
    <StoryCarousel
      v-else
      :stories="stories"
    />

    <p
      v-if="hidden"
      class="text-xs text-muted"
    >
      {{ $t('home.andMore', { count: hidden }, hidden) }}
    </p>
  </section>
</template>
