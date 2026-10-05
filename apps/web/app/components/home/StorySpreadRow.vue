<script setup lang="ts">
import { spectrumModel, talliedNewsrooms } from '#shared/domain/spectrum'
import type { ResolvedCard } from '#shared/domain/story'

/**
 * A story whose covering newsrooms lie far apart, as an article row with the
 * distance beside it: the tally by side, and beneath it the two ends by name
 * -- the covering newsroom furthest left and the one furthest right, which
 * says where they stand relative to each other, not which side either is on.
 *
 * Left-aligned like every other row on the page. The poles are named because
 * «Am weitesten auseinander» says nothing a reader can check otherwise. The
 * spread as a number is no longer printed anywhere on the front page (owner,
 * 2026-09-07): «Spannweite 64» meant nothing without the scale beside it.
 */
const props = defineProps<{ story: ResolvedCard }>()

const localePath = useLocalePath()
const { t } = useI18n()

const model = computed(() => spectrumModel(props.story.outlets))
const ends = computed(() => {
  const bins = model.value.bins
  if (bins.length < 1) return null
  const first = bins[0]!.points.at(-1) ?? bins[0]!.points[0]!
  const last = bins[bins.length - 1]!.points[0]!
  return first.key === last.key ? null : { left: first, right: last }
})
const age = useStoryAge(() => props.story)
const to = computed(() => localePath(`/story/${props.story.slug}`))
const { isStorySeen } = useReadMarks()
const seen = computed(() => isStorySeen(props.story.slug))
</script>

<template>
  <article class="grid grid-cols-1 gap-4 py-7 md:grid-cols-[minmax(0,1fr)_280px] md:gap-12">
    <div class="min-w-0">
      <p class="flex items-baseline justify-between gap-3 text-micro text-muted">
        <span>
          {{ t('story.newsroomCount', { n: talliedNewsrooms(story.outlets) }, talliedNewsrooms(story.outlets)) }}<CommentaryCount :story="story" />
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
          class="headline text-feature transition-colors group-hover:text-ink-600"
          :class="seen ? 'text-muted' : ''"
        >
          {{ story.title }}
        </h3>
      </NuxtLink>
      <p
        v-if="story.summary"
        class="mt-2 text-note leading-normal text-muted line-clamp-2"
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
      <!-- The two ends of this story's coverage, each whole on its own line
           and on its own side, mirroring the dots above: left end left, right
           end right. Side by side in 280 px both names were cut («WOZ Die
           Wochenzeit…», «Blick RECH…»); with «am weitesten links» spelled out
           they wrapped instead. And a bare «rechts» beside the right end read
           as a classification: on 2026-10-05 it stood beside Blick, which fög
           places in the centre. Screen readers and the tooltip say in words
           what the arrows show. -->
      <p
        v-if="ends"
        class="flex flex-col gap-0.5 text-meta leading-snug text-muted"
      >
        <span :title="$t('spectrum.furthestLeft')">
          <span aria-hidden="true">← </span><span class="sr-only">{{ $t('spectrum.furthestLeft') }}: </span>{{ ends.left.name }}
        </span>
        <span
          class="self-end text-right"
          :title="$t('spectrum.furthestRight')"
        >
          <span class="sr-only">{{ $t('spectrum.furthestRight') }}: </span>{{ ends.right.name }}<span aria-hidden="true"> →</span>
        </span>
      </p>
    </div>
  </article>
</template>
