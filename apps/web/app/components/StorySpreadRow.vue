<script setup lang="ts">
import type { StorySummary } from '~/client'

/**
 * A story whose covering newsrooms lie far apart, as an article row with the
 * distance beside it: the tally by side, and beneath it the two poles by name
 * -- the newsroom furthest left and the one furthest right.
 *
 * Left-aligned like every other row on the page. The poles are named because
 * «Am weitesten auseinander» says nothing a reader can check otherwise; the
 * spread itself is the number in the kicker, computed from the fög values even
 * though the page no longer draws them.
 */
const props = defineProps<{ story: StorySummary }>()

const localePath = useLocalePath()
const { t, locale } = useI18n()

const model = computed(() => spectrumModel(props.story.outlets))
const ends = computed(() => {
  const bins = model.value.bins
  if (bins.length < 1) return null
  const first = bins[0]!.points.at(-1) ?? bins[0]!.points[0]!
  const last = bins[bins.length - 1]!.points[0]!
  return first.key === last.key ? null : { left: first, right: last }
})
const spread = computed(() => {
  const value = props.story.coverage?.lean_spread
  return value == null ? null : Math.round(value)
})
const age = computed(() => relativeAge(props.story.first_published_at, locale.value))
const to = computed(() => localePath(`/story/${props.story.slug}`))
const { isStorySeen } = useReadMarks()
const seen = computed(() => isStorySeen(props.story.slug))
</script>

<template>
  <article class="grid grid-cols-1 gap-4 py-4 md:grid-cols-[minmax(0,1fr)_280px] md:gap-10">
    <div class="min-w-0">
      <p class="flex items-baseline justify-between gap-3 text-[11px] text-muted">
        <span>
          {{ t('story.newsroomCount', { n: story.newsroom_count }, story.newsroom_count) }}<template v-if="spread !== null"> · {{ t('story.spreadShort', { n: spread }) }}</template>
        </span>
        <span
          v-if="age"
          class="tabular-nums"
        >{{ age }}</span>
      </p>
      <NuxtLink
        :to="to"
        class="group mt-1 block"
      >
        <h3
          class="headline text-[20px] transition-colors group-hover:text-ink-600"
          :class="seen ? 'text-muted' : ''"
        >
          {{ story.title }}
        </h3>
      </NuxtLink>
      <p
        v-if="story.summary"
        class="mt-1.5 text-[13.5px] leading-snug text-muted line-clamp-2"
      >
        {{ story.summary }}
      </p>
    </div>

    <!-- The distance: the tally, then who stands at either end of it. -->
    <div class="flex flex-col justify-center gap-2 md:border-l md:border-default md:pl-6">
      <div class="flex items-center gap-3">
        <LeanDots
          class="min-w-0 flex-1"
          :outlets="story.outlets"
          :flags="story.coverage?.flags"
          size="sm"
        />
        <RegionMap
          :by-language="story.coverage?.by_language"
          :tracked="story.coverage?.newsrooms_tracked"
          :size="40"
          compact
        />
      </div>
      <p
        v-if="ends"
        class="flex items-baseline justify-between gap-3 text-[11.5px] leading-snug text-muted"
      >
        <span class="min-w-0 truncate"><span class="text-[10px] font-semibold uppercase tracking-[0.06em]">{{ $t('spectrum.left') }}</span> {{ ends.left.name }}</span>
        <span class="min-w-0 truncate text-right">{{ ends.right.name }} <span class="text-[10px] font-semibold uppercase tracking-[0.06em]">{{ $t('spectrum.right') }}</span></span>
      </p>
    </div>
  </article>
</template>
