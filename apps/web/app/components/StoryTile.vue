<script setup lang="ts">
import type { StorySummary } from '~/client'

const props = defineProps<{
  story: StorySummary
  /** 'lead' is the hero, 'card' a grid tile, 'row' a dense list entry. */
  variant?: 'lead' | 'card' | 'row'
}>()

const localePath = useLocalePath()
const variant = computed(() => props.variant ?? 'card')
</script>

<template>
  <component
    :is="variant === 'lead' ? 'div' : 'article'"
    :class="variant === 'lead' ? 'space-y-4' : 'space-y-2'"
  >
    <!-- Meta line first, as in the reference design, but carrying counts
         instead of a category and a date: the counts are the story here. -->
    <div class="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted">
      <UTooltip :text="$t('story.syndicationHint')">
        <span class="underline decoration-dotted">
          {{ $t('story.counts', { articles: story.article_count, newsrooms: story.newsroom_count }) }}
        </span>
      </UTooltip>
      <span aria-hidden="true">·</span>
      <span class="uppercase tracking-wide">{{ (story.language_coverage ?? []).join(' / ') }}</span>
      <template v-if="story.coverage?.lean_spread != null">
        <span aria-hidden="true">·</span>
        <span>{{ $t('coverage.spread', { spread: Math.round(story.coverage.lean_spread) }) }}</span>
      </template>
    </div>

    <NuxtLink
      :to="localePath(`/story/${story.slug}`)"
      class="block group"
    >
      <h3
        :class="variant === 'lead'
          ? 'text-3xl md:text-4xl font-bold leading-tight tracking-tight'
          : variant === 'row' ? 'text-sm font-medium leading-snug' : 'text-lg font-semibold leading-snug'"
        class="group-hover:text-primary transition-colors"
      >
        {{ story.title }}
      </h3>
    </NuxtLink>

    <CoverageBar
      :coverage="story.coverage"
      :compact="variant !== 'lead'"
    />
  </component>
</template>
