<script setup lang="ts">
import type { StorySummary } from '~/client'

/**
 * One story, at a fixed height.
 *
 * Every text block is line-clamped and the image has a fixed aspect, so a
 * long headline can no longer make one tile taller than its neighbours — tiles
 * of differing heights were what made the grid feel unorganised.
 */
const props = defineProps<{
  story: StorySummary
  /** 'card' is a grid tile, 'row' a dense list entry with a thumbnail. */
  variant?: 'card' | 'row'
}>()

const localePath = useLocalePath()
const variant = computed(() => props.variant ?? 'card')
const to = computed(() => localePath(`/story/${props.story.slug}`))

/**
 * Relative age, with the granularity the age deserves: minutes for something
 * an hour old, days for something from last week. Intl does the localisation,
 * so this reads correctly in all three languages without a table of strings.
 */
const { locale } = useI18n()
const age = computed(() => {
  const published = props.story.first_published_at
  if (!published) return null
  const seconds = (Date.now() - new Date(published).getTime()) / 1000
  const format = new Intl.RelativeTimeFormat(locale.value, { numeric: 'auto' })
  const steps: [Intl.RelativeTimeFormatUnit, number][] = [
    ['minute', 60],
    ['hour', 3600],
    ['day', 86400],
    ['week', 604800],
    ['month', 2629800]
  ]
  let chosen: [Intl.RelativeTimeFormatUnit, number] = steps[0]!
  for (const step of steps) {
    if (seconds >= step[1]) chosen = step
  }
  return format.format(-Math.max(1, Math.round(seconds / chosen[1])), chosen[0])
})

/** Only the flags worth a badge, in priority order, capped at two. */
const BADGES = ['for_the_left', 'for_the_right', 'contested', 'public_only']
const badges = computed(() =>
  BADGES.filter(flag => (props.story.coverage?.flags ?? []).includes(flag)).slice(0, 2)
)
</script>

<template>
  <article
    :class="variant === 'row'
      ? 'flex gap-3 items-start'
      : 'flex flex-col gap-3 h-full'"
  >
    <NuxtLink
      :to="to"
      :class="variant === 'row' ? 'w-20 shrink-0' : 'block'"
    >
      <PreviewImage
        :src="story.preview_image_url"
        :alt="story.title"
        :ratio="variant === 'row' ? 'square' : 'wide'"
        :rounded="variant === 'row' ? 'rounded-lg' : 'rounded-xl'"
      />
    </NuxtLink>

    <div :class="variant === 'row' ? 'min-w-0 flex-1 space-y-1' : 'flex flex-1 flex-col gap-2'">
      <!-- Counts left, age right, as in the reference design's meta line. -->
      <div class="flex items-baseline justify-between gap-2 text-[11px] text-muted">
        <UTooltip :text="$t('story.syndicationHint')">
          <span class="underline decoration-dotted whitespace-nowrap">
            {{ $t('story.counts', { articles: story.article_count, newsrooms: story.newsroom_count }) }}
          </span>
        </UTooltip>
        <span
          v-if="age"
          class="whitespace-nowrap tabular-nums"
        >{{ age }}</span>
      </div>

      <NuxtLink
        :to="to"
        class="block group"
      >
        <h3
          class="headline group-hover:text-primary-700 transition-colors line-clamp-2"
          :class="variant === 'row' ? 'text-[13px]' : 'text-base'"
        >
          {{ story.title }}
        </h3>
      </NuxtLink>

      <p
        v-if="story.summary && variant === 'card'"
        class="text-[13px] leading-snug text-muted line-clamp-3"
      >
        {{ story.summary }}
      </p>

      <div
        v-if="badges.length"
        class="flex flex-wrap gap-1"
      >
        <UTooltip
          v-for="flag in badges"
          :key="flag"
          :text="$t(`tag.${flag}Hint`)"
        >
          <UBadge
            variant="soft"
            size="sm"
            class="rounded-full"
          >
            {{ $t(`tag.${flag}`) }}
          </UBadge>
        </UTooltip>
      </div>

      <!-- Pushed to the bottom so the bars line up across a row of tiles. -->
      <div :class="variant === 'card' ? 'mt-auto flex items-end gap-2' : 'flex items-center gap-2'">
        <div class="min-w-0 flex-1">
          <CoverageBar
            :coverage="story.coverage"
            compact
          />
        </div>
        <RegionMap
          :by-language="story.coverage?.by_language"
          :size="variant === 'row' ? 36 : 52"
        />
      </div>
    </div>
  </article>
</template>
