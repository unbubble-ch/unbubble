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
 * No "and N more" in the heads any more: a block shows what it was given,
 * and where a column is long it offers to unfold rather than to count.
 */
const props = defineProps<{
  title: string
  hint?: string
  stories: StorySummary[]
  layout?: 'carousel' | 'feature' | 'spread' | 'trilingual' | 'voices' | 'classic' | 'ledger'
  /** Show preview images on the tiles (carousel only; feature has its own rule). */
  image?: boolean
  /** A smaller head, for a column inside a wider block. */
  minor?: boolean
  /** Head the column with the map, one region lit. */
  region?: 'de' | 'fr' | 'it'
  /** Ledger: how many entries before the fold. */
  fold?: number
}>()

const layout = computed(() => props.layout ?? 'carousel')

/** Ledger: everything after the fold is one click away, never a count. */
const unfolded = ref(false)
const foldAt = computed(() => props.fold ?? 4)
const ledgerEntries = computed(() =>
  unfolded.value ? props.stories : props.stories.slice(0, foldAt.value)
)
const folded = computed(() => Math.max(0, props.stories.length - foldAt.value))
watch(() => props.stories.map(s => s.id).join(), () => {
  unfolded.value = false
})
</script>

<template>
  <section
    v-if="stories.length"
    :class="[
      minor ? 'space-y-3' : 'space-y-5',
      layout === 'voices' ? 'bg-ink-950 text-[var(--color-paper)] px-6 py-7 -mx-5 sm:-mx-8 sm:px-8' : ''
    ]"
  >
    <header
      class="flex flex-wrap items-baseline gap-x-4 gap-y-1"
      :class="minor ? 'border-b border-default pb-2' : layout === 'voices' ? 'border-t border-[var(--color-paper)]/30 pt-4' : 'section-rule pt-4'"
    >
      <RegionMap
        v-if="region"
        :by-language="{ [region]: 1 }"
        :tracked="{ [region]: 1 }"
        :size="44"
        class="-mt-1 mr-1"
      />
      <h2
        class="font-semibold uppercase tracking-[0.08em]"
        :class="minor ? 'text-[11px] text-muted' : 'text-[13px]'"
      >
        {{ title }}<span
          v-if="minor"
          class="font-normal normal-case tracking-normal"
        > · {{ $t('home.storyCount', { n: stories.length }, stories.length) }}</span>
      </h2>
      <p
        v-if="hint && !minor"
        class="text-[13px]"
        :class="layout === 'voices' ? 'opacity-70' : 'text-muted'"
      >
        {{ hint }}
      </p>
    </header>

    <StoryFeatureSplit
      v-if="layout === 'feature'"
      :stories="stories"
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
      class="grid gap-8 sm:grid-cols-2 lg:grid-cols-4 [&>*+*]:border-l [&>*+*]:border-default [&>*+*]:pl-6 [&>*]:-ml-1"
    >
      <StoryTrilingualTile
        v-for="story in stories.slice(0, 4)"
        :key="story.id"
        :story="story"
      />
    </div>

    <div
      v-else-if="layout === 'voices'"
      class="grid gap-8 sm:grid-cols-2 lg:grid-cols-4"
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

    <!-- A blind spot's ledger: stacked entries, instruments beneath, a fold. -->
    <div
      v-else-if="layout === 'ledger'"
      class="divide-y divide-default"
    >
      <StoryTile
        v-for="story in ledgerEntries"
        :key="story.id"
        :story="story"
        variant="row"
        stacked
        with-summary
        class="py-4 first:pt-0"
      />
      <button
        v-if="folded && !unfolded"
        type="button"
        class="w-full py-3 text-left text-[13px] text-muted hover:text-default"
        @click="unfolded = true"
      >
        + {{ $t('home.showAll', { n: stories.length }) }}
      </button>
    </div>

    <StoryCarousel
      v-else
      :stories="stories"
      :image="image"
    />
  </section>
</template>
