<script setup lang="ts">
import type { StorySummary } from '~/client'

/**
 * One horizontal row of stories, scrolled with arrows.
 *
 * Native scroll-snap rather than a JS carousel: the row is already scrollable by
 * touch and trackpad without any script, the arrows only add a keyboard and
 * mouse affordance on top, and nothing about it breaks when hydration is slow.
 * Every card stays in the DOM, so a crawler sees the whole row.
 */
const props = defineProps<{ stories: StorySummary[], image?: boolean }>()

const track = ref<HTMLElement | null>(null)
const atStart = ref(true)
const atEnd = ref(false)

/**
 * Whether the row overflows at all. Without this the arrows appear on a row of
 * two cards that has nowhere to scroll, which reads as a broken control.
 */
const scrollable = ref(false)

function measure() {
  const el = track.value
  if (!el) return
  // 2px of slack: sub-pixel layout means scrollLeft rarely lands exactly on the
  // maximum, so an exact comparison leaves the right arrow permanently enabled.
  scrollable.value = el.scrollWidth > el.clientWidth + 2
  atStart.value = el.scrollLeft <= 2
  atEnd.value = el.scrollLeft + el.clientWidth >= el.scrollWidth - 2
}

function page(direction: -1 | 1) {
  const el = track.value
  if (!el) return
  // Nine tenths of a viewport, so the card at the edge stays partly visible and
  // the reader keeps their place instead of being teleported.
  el.scrollBy({ left: direction * el.clientWidth * 0.9, behavior: 'smooth' })
}

let observer: ResizeObserver | undefined

onMounted(() => {
  measure()
  if (track.value && 'ResizeObserver' in window) {
    observer = new ResizeObserver(measure)
    observer.observe(track.value)
  }
})

onBeforeUnmount(() => observer?.disconnect())

// Re-measure when the row's contents change: switching language or reloading
// the feed replaces the cards, and stale arrow state would either hide a
// scrollable row's controls or offer controls that do nothing.
watch(() => props.stories.map(s => s.id).join(), () => nextTick(measure))
</script>

<template>
  <div class="relative">
    <div
      ref="track"
      class="flex snap-x snap-mandatory gap-8 overflow-x-auto scroll-smooth pb-2
             [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
      @scroll.passive="measure"
    >
      <StoryTile
        v-for="story in stories"
        :key="story.id"
        :story="story"
        variant="card"
        :image="image"
        class="w-[19rem] shrink-0 snap-start border-l border-default pl-8 first:border-l-0 first:pl-0 sm:w-[21rem]"
      />
    </div>

    <!-- Arrows sit outside the scroll container so they do not scroll away with
         it, and are hidden entirely when the row fits: a control that cannot do
         anything is worse than no control. -->
    <template v-if="scrollable">
      <button
        v-show="!atStart"
        type="button"
        class="absolute -left-3 top-1/2 grid size-9 -translate-y-1/2 place-items-center
               border border-default bg-[var(--color-surface)] shadow-sm transition-colors
               hover:border-ink-950 focus-visible:outline-2
               focus-visible:outline-offset-2 focus-visible:outline-ink-950"
        :aria-label="$t('home.scrollBack')"
        @click="page(-1)"
      >
        <UIcon
          name="i-lucide-chevron-left"
          class="size-5"
        />
      </button>
      <button
        v-show="!atEnd"
        type="button"
        class="absolute -right-3 top-1/2 grid size-9 -translate-y-1/2 place-items-center
               border border-default bg-[var(--color-surface)] shadow-sm transition-colors
               hover:border-ink-950 focus-visible:outline-2
               focus-visible:outline-offset-2 focus-visible:outline-ink-950"
        :aria-label="$t('home.scrollForward')"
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
