<script setup lang="ts">
import type { StorySummary } from '~/client'

const props = defineProps<{
  story: StorySummary
  /** 'card' is a grid tile, 'row' a dense list entry with a thumbnail. */
  variant?: 'card' | 'row'
}>()

const localePath = useLocalePath()
const variant = computed(() => props.variant ?? 'card')
const to = computed(() => localePath(`/story/${props.story.slug}`))
</script>

<template>
  <article :class="variant === 'row' ? 'flex gap-3 items-start' : 'space-y-3'">
    <NuxtLink
      :to="to"
      :class="variant === 'row' ? 'w-24 shrink-0' : 'block'"
    >
      <PreviewImage
        :src="story.preview_image_url"
        :alt="story.title"
        :ratio="variant === 'row' ? 'square' : 'wide'"
        :rounded="variant === 'row' ? 'rounded-lg' : 'rounded-xl'"
      />
    </NuxtLink>

    <div :class="variant === 'row' ? 'min-w-0 space-y-1.5' : 'space-y-2'">
      <!-- Meta line, as in the template, but carrying the counts rather than a
           category and a date: here the counts are the story. -->
      <div class="flex flex-wrap items-center gap-x-2 text-[11px] text-muted">
        <UTooltip :text="$t('story.syndicationHint')">
          <span class="underline decoration-dotted">
            {{ $t('story.counts', { articles: story.article_count, newsrooms: story.newsroom_count }) }}
          </span>
        </UTooltip>
        <span aria-hidden="true">·</span>
        <span class="uppercase tracking-wide">{{ (story.language_coverage ?? []).join('/') }}</span>
      </div>

      <NuxtLink
        :to="to"
        class="block group"
      >
        <h3
          class="headline group-hover:text-primary-700 transition-colors"
          :class="variant === 'row' ? 'text-[13px] leading-snug' : 'text-base leading-snug'"
        >
          {{ story.title }}
        </h3>
      </NuxtLink>

      <CoverageBar
        :coverage="story.coverage"
        compact
      />
    </div>
  </article>
</template>
