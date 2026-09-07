<script setup lang="ts">
import type { StorySummary } from '~/client'

/**
 * One block of the front page, headed the way a newspaper heads a section:
 * a strong rule, the label in small caps, the basis of the claim beside it.
 *
 * Each block has the form its data asks for (`layout`), which is what keeps
 * a long page from reading as one grid repeated: a feature split for the
 * broad stories, spread rows for the most distant, a ledger for a blind
 * spot, map-led tiles for the stories that crossed all three borders, an ink
 * band for single voices, a classic list for the latest. The header grammar
 * stays the same throughout; the variety is in the bodies.
 *
 * No "and N more" in the heads, and no fold either (owner, 2026-09-02):
 * nothing on the home page hides behind a click. A block shows everything it
 * was given, so the caller decides the count -- which is also how the
 * blind-spot pair stays level: both columns receive the same number.
 */
const props = defineProps<{
  title: string
  hint?: string
  stories: StorySummary[]
  layout?: 'carousel' | 'feature' | 'spread' | 'trilingual' | 'voices' | 'classic' | 'ledger' | 'rhythm'
  /** Show preview images on the tiles (carousel, rhythm; feature has its own rule). */
  image?: boolean
  /** Head the column with the map: one region lit, or all three ('all'). */
  region?: 'de' | 'fr' | 'it' | 'all'
}>()

/** The map beside the head: every named region fully lit. */
const regionShare = computed(() => {
  if (!props.region) return null
  const codes = props.region === 'all' ? (['de', 'fr', 'it'] as const) : [props.region]
  return Object.fromEntries(codes.map(code => [code, 1]))
})

const layout = computed(() => props.layout ?? 'carousel')

/**
 * Grid sections size their columns to what they actually hold. A four-column
 * grid holding three stories shows a hole exactly the shape of a missing
 * story, which reads as a bug, not as scarcity (owner's rule: no slot may
 * look like it is waiting for content). Stacking on small screens is fine --
 * a single column has no holes -- so only the wide layouts vary.
 */
const GRID_COLS: Record<number, string> = {
  1: 'grid-cols-1',
  2: 'sm:grid-cols-2',
  3: 'sm:grid-cols-3',
  4: 'sm:grid-cols-2 lg:grid-cols-4'
}

function gridFor(n: number): string {
  return GRID_COLS[Math.max(1, Math.min(4, n))]!
}

/**
 * The rhythm layout: rows of two, then one wide, alternating until the
 * stories run out (owner, 2026-09-02 -- the picture-less feature split
 * looked wrong, a steady 2-1-2-1 cadence does not need one). A "two" row
 * left with a single story renders wide instead: no pair may show a hole
 * where its partner would sit.
 */
const rhythmRows = computed<StorySummary[][]>(() => {
  const rows: StorySummary[][] = []
  let index = 0
  let pair = true
  while (index < props.stories.length) {
    const take = pair ? Math.min(2, props.stories.length - index) : 1
    rows.push(props.stories.slice(index, index + take))
    index += take
    pair = !pair
  }
  return rows
})
</script>

<template>
  <section
    v-if="stories.length"
    :class="[
      // Tight below the head, wide above the section (the page's space-y):
      // the asymmetry is what makes a head visually own its stories instead
      // of floating between two sections belonging to neither.
      'space-y-6',
      layout === 'voices' ? 'bg-ink-950 text-[var(--color-paper)] px-6 py-10 -mx-5 sm:-mx-8 sm:px-8' : ''
    ]"
    :data-ink-band="layout === 'voices' ? '' : undefined"
  >
    <!-- The head is a rubric: thick bar, then the section name as an
         inverted tag -- paper-on-ink, the one treatment no story ever wears,
         so it reads as chrome rather than competing with headlines -- and
         the hint in its quiet line beside it. The ink band carries no bar:
         its edge against the paper already is one. -->
    <header
      class="flex flex-wrap items-center gap-x-4 gap-y-2 pt-3"
      :class="layout === 'voices' ? '' : 'section-bar'"
    >
      <RegionMap
        v-if="regionShare"
        :by-language="regionShare"
        :tracked="regionShare"
        :size="40"
        class="-my-1"
      />
      <h2
        class="section-tag"
        :class="layout === 'voices' ? 'section-tag--paper' : ''"
      >
        {{ title }}
      </h2>
      <p
        v-if="hint"
        class="text-[13.5px]"
        :class="layout === 'voices' ? 'opacity-75' : 'text-muted'"
      >
        {{ hint }}
      </p>
    </header>

    <StoryFeatureSplit
      v-if="layout === 'feature'"
      :stories="stories"
      :image="image"
    />

    <div
      v-else-if="layout === 'spread'"
      class="divide-y divide-default"
    >
      <StorySpreadRow
        v-for="story in stories.slice(0, 5)"
        :key="story.id"
        :story="story"
      />
    </div>

    <div
      v-else-if="layout === 'trilingual'"
      class="grid gap-10 [&>*+*]:border-l [&>*+*]:border-default [&>*+*]:pl-8 [&>*]:-ml-1"
      :class="gridFor(Math.min(stories.length, 4))"
    >
      <StoryTrilingualTile
        v-for="story in stories.slice(0, 4)"
        :key="story.id"
        :story="story"
      />
    </div>

    <div
      v-else-if="layout === 'voices'"
      class="grid gap-10"
      :class="gridFor(Math.min(stories.length, 4))"
    >
      <StoryVoice
        v-for="story in stories.slice(0, 4)"
        :key="story.id"
        :story="story"
      />
    </div>

    <!-- The latest, classically: time, headline, tally, as long as the list. -->
    <ol
      v-else-if="layout === 'classic'"
      class="divide-y divide-default"
    >
      <li
        v-for="story in stories"
        :key="story.id"
      >
        <StoryClassicRow :story="story" />
      </li>
    </ol>

    <!-- The rhythm: two side by side, then one wide, repeating. The wide
         row uses the two-column row tile (text left, instruments right),
         so the cadence alternates in form as well as in count. -->
    <div
      v-else-if="layout === 'rhythm'"
      class="divide-y divide-default"
    >
      <div
        v-for="(group, index) in rhythmRows"
        :key="index"
        class="py-8 first:pt-0 last:pb-0"
      >
        <!-- Symmetric inner padding rather than a gap: with `gap-10` plus
             `pl-10` on the second card, the two columns had different
             content widths, so two 16/10 pictures came out at different
             heights and the row no longer aligned. -->
        <div
          v-if="group.length === 2"
          class="grid gap-y-10 md:grid-cols-2 md:[&>*:first-child]:pr-10 md:[&>*+*]:border-l md:[&>*+*]:border-default md:[&>*+*]:pl-10"
        >
          <StoryTile
            v-for="story in group"
            :key="story.id"
            :story="story"
            variant="card"
            :image="image"
            image-ratio="banner"
          />
        </div>
        <StoryTile
          v-else
          :story="group[0]!"
          variant="row"
          size="lg"
          :image="image"
        />
      </div>
    </div>

    <!-- A ledger: stacked entries, instruments beneath. All of them, always
         -- nothing on the home page hides behind a click. (The blind-spot
         pair no longer renders through this: it is one shared grid on the
         page itself, so its hairlines align across both columns.) -->
    <div
      v-else-if="layout === 'ledger'"
      class="divide-y divide-default"
    >
      <StoryTile
        v-for="story in stories"
        :key="story.id"
        :story="story"
        variant="row"
        stacked
        class="py-6 first:pt-0 last:pb-0"
      />
    </div>

    <StoryCarousel
      v-else
      :stories="stories"
      :image="image"
    />
  </section>
</template>
