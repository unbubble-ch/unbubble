<script setup lang="ts">
import { useResizeObserver, useScroll } from '@vueuse/core'
import { swissDateFormat } from '#shared/domain/locales'
import { talliedNewsrooms } from '#shared/domain/spectrum'
import type { ResolvedSubjectEntry } from '#shared/domain/story'

/**
 * One subject's stories on a hairline, newest first (docs/decisions/0032).
 *
 * Three steps fill the width; more scroll sideways with arrows. That is the
 * one exception to the home page's rule that nothing scrolls sideways (owner,
 * 2026-09-16), taken by the owner on 2026-10-05 for this band only: at four
 * across a step got 170 px and its headline and instruments were cramped,
 * and cutting the row at three would hide how the subject began. On a phone
 * the steps stack as a list on a left rule and nothing scrolls.
 *
 * Native scroll-snap, as the retired `StoryCarousel` used: the row scrolls by
 * touch and trackpad without script, and the arrows only add a mouse and
 * keyboard affordance on top.
 */
const props = defineProps<{ entries: ResolvedSubjectEntry[] }>()

const { t, locale } = useI18n()
const localePath = useLocalePath()
const { isStorySeen } = useReadMarks()

const dateFormat = computed(() =>
  swissDateFormat(locale.value, { day: 'numeric', month: 'short' })
)
const steps = computed(() =>
  props.entries.map(entry => ({
    ...entry,
    date: entry.reported_at ? dateFormat.value.format(new Date(entry.reported_at)) : '',
    newsrooms: talliedNewsrooms(entry.story.outlets)
  }))
)

const track = ref<HTMLElement | null>(null)
// 2 px of slack: sub-pixel layout rarely lands scrollLeft exactly on the end.
const { arrivedState, measure } = useScroll(track, { offset: { left: 2, right: 2 } })
// By hand, not `useElementOverflow`, for the reason `StoryCarousel` recorded:
// in @vueuse/core 14.4.0 it throws on every call.
const scrollable = ref(false)

function remeasure() {
  const el = track.value
  if (el) scrollable.value = el.scrollWidth > el.clientWidth + 2
  measure()
}

// `useScroll` sees mutations only; a resize changes the overflow without one.
useResizeObserver(track, remeasure)
watch(() => props.entries.map(e => e.story.id).join(), () => nextTick(remeasure))

function page(direction: -1 | 1) {
  const el = track.value
  if (!el) return
  // One step at a time: the reader keeps their place in the chronology.
  const step = el.firstElementChild?.getBoundingClientRect().width ?? el.clientWidth / 3
  el.scrollBy({ left: direction * step, behavior: 'smooth' })
}
</script>

<template>
  <div class="relative min-w-0">
    <ol
      ref="track"
      class="flex flex-col border-l border-default md:flex-row md:snap-x md:snap-mandatory
             md:overflow-x-auto md:border-l-0 md:pt-[5px] md:scroll-smooth
             [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
    >
      <li
        v-for="(entry, index) in steps"
        :key="entry.story.id"
        class="relative flex flex-col pb-4 pl-5 md:w-1/3 md:shrink-0 md:snap-start md:border-t
               md:border-default md:pb-0 md:pl-0 md:pr-6 md:pt-4"
      >
        <!-- The step's mark: on the rule's left edge on a phone, on the
             rule's top on a wide screen, where the track's 5 px top padding
             keeps its upper half from being clipped by the scroll container.
             Filled for the newest step. -->
        <span
          aria-hidden="true"
          class="absolute -left-[5px] top-1.5 size-[9px] rounded-full border border-current text-default md:-top-[5px] md:left-0"
          :class="index === 0 ? 'bg-current' : 'bg-default'"
        />
        <p class="flex items-baseline gap-2 text-note tabular-nums md:pt-1">
          <span class="font-semibold">{{ entry.date }}</span>
          <span>{{ t('story.newsroomCount', { n: entry.newsrooms }, entry.newsrooms) }}</span>
        </p>
        <NuxtLink
          :to="localePath(`/story/${entry.story.slug}`)"
          class="group mt-1 block"
        >
          <span
            class="headline text-read group-hover:underline decoration-1 underline-offset-4"
            :class="isStorySeen(entry.story.slug) ? 'text-muted' : 'text-default'"
          >{{ entry.story.title }}</span>
        </NuxtLink>
        <!-- The same two instruments as every tile, at the foot of the step
             so a row's instruments line up whatever its headlines wrap to. -->
        <div class="mt-auto flex items-center gap-3 pt-3">
          <LeanDots
            class="min-w-0 flex-1"
            :outlets="entry.story.outlets"
            :flags="entry.story.coverage?.flags"
            size="sm"
          />
          <RegionMap
            :by-language="entry.story.coverage?.by_language"
            :tracked="entry.story.coverage?.newsrooms_tracked"
            :size="40"
            compact
          />
        </div>
      </li>
    </ol>

    <!-- Outside the track so they do not scroll with it, and absent when the
         row fits: a control that cannot do anything is worse than none. On a
         wide screen the back arrow sits in the gap beside the subject's name,
         where it covers no headline; below that the name stands above the
         row, and both arrows keep inside its edges so the page never
         scrolls sideways. -->
    <template v-if="scrollable">
      <button
        v-show="!arrivedState.left"
        type="button"
        class="absolute left-0 top-1/2 hidden size-9 lg:-left-10 -translate-y-1/2 place-items-center border
               border-default bg-default shadow-sm transition-colors hover:border-ink-950
               focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink-950 md:grid"
        :aria-label="t('home.scrollBack')"
        @click="page(-1)"
      >
        <UIcon
          name="i-lucide-chevron-left"
          class="size-5"
        />
      </button>
      <button
        v-show="!arrivedState.right"
        type="button"
        class="absolute right-0 top-1/2 hidden size-9 lg:-right-4 -translate-y-1/2 place-items-center border
               border-default bg-default shadow-sm transition-colors hover:border-ink-950
               focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink-950 md:grid"
        :aria-label="t('home.scrollForward')"
        @click="page(1)"
      >
        <UIcon
          name="i-lucide-chevron-right"
          class="size-5"
        />
      </button>
    </template>
  </div>
</template>
