<script setup lang="ts">
import type { OutletRead, Perspective, StorySource, SynthesisClaim } from '~/client'

/**
 * The cards in one bubble column, capped, with a button for the rest.
 *
 * A well-covered story runs to fourteen articles and the page was rendering all
 * of them in every column, so the two lenses below the fold became a very long
 * scroll before a reader had decided whether they wanted one. Five is enough to
 * show what a column contains and what its range is.
 *
 * Extracted rather than repeated: the same list is rendered three times — the
 * left/centre/right columns, the unrated strip and the language columns — and
 * three copies of "show five, then the rest" is three places for the count to
 * drift apart.
 *
 * Everything stays in the DOM decision, not a fetch: the articles are already in
 * the payload the page was served with, so "load more" is instant and works
 * without JavaScript having to talk to anyone. Nothing is hidden from a crawler
 * either — expanding is a client-side reveal of data already in the HTML.
 */
type Entry = {
  source: StorySource
  article: NonNullable<StorySource['article']>
  key: string
}

const props = defineProps<{
  entries: Entry[]
  perspectiveBySlug: Record<string, Perspective | undefined>
  claimsFor: (slug: string) => SynthesisClaim[]
  outlets: OutletRead[]
  firstId?: string | null
  /**
   * Whether an entry passes the reader's source filter. Entries that fail are
   * already sorted last by the caller; this dims them so it is visible *why*
   * they are at the bottom. Passed as a predicate rather than a boolean per
   * entry so the column and this list cannot disagree about which is which.
   */
  dimmed?: (entry: Entry) => boolean
}>()

function faded(entry: Entry): boolean {
  return props.dimmed ? !props.dimmed(entry) : false
}

/** How many cards a column shows before asking. */
const INITIAL = 5

const expanded = ref(false)

// Collapse again when the column's contents change underneath us — switching
// lens or re-sorting hands this component a different list, and leaving it
// expanded would mean the reader's "show more" silently applies to a set they
// never asked about.
watch(() => props.entries.map(e => e.key).join(), () => {
  expanded.value = false
})

const visible = computed(() =>
  expanded.value ? props.entries : props.entries.slice(0, INITIAL)
)
const hidden = computed(() => Math.max(0, props.entries.length - INITIAL))
</script>

<template>
  <!-- Dimmed, not hidden. Opacity plus a transition rather than `display: none`
       so the card stays readable, stays in the tab order and stays in the HTML
       a crawler sees -- the reader's filter changes emphasis, not the record of
       who covered the story. -->
  <div
    v-for="entry in visible"
    :key="entry.key"
    :class="faded(entry) ? 'opacity-45 transition-opacity hover:opacity-100' : ''"
  >
    <BubbleCard
      :source="entry.source"
      :article="entry.article"
      :perspective="perspectiveBySlug[entry.source.outlet.slug]"
      :claims="claimsFor(entry.source.outlet.slug)"
      :outlets="outlets"
      :first="entry.article.id === firstId"
    />
  </div>
  <button
    v-if="hidden && !expanded"
    type="button"
    class="w-full rounded-lg border border-dashed border-default px-3 py-2 text-xs text-muted transition-colors hover:border-[var(--color-pine-600)] hover:text-default"
    @click="expanded = true"
  >
    {{ $t('story.showMoreArticles', { count: hidden }, hidden) }}
  </button>
</template>
