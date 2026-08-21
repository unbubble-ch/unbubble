<script setup lang="ts">
import type { StorySource } from '~/client'

/**
 * Who reported this story: one row per counted newsroom.
 *
 * The grouping is the API's, not this component's. Grouping here instead meant
 * the filter counted articles while the sidebar counted newsrooms, so the page
 * showed "Mitte 4" next to a sidebar saying "Mitte · 3" and listed Watson
 * twice. Now the rows are the newsrooms the story gate counted, and the counts
 * agree because there is only one grouping.
 */
const props = defineProps<{
  sources: StorySource[]
  /** False when a tab label already says "Originalartikel" above this. */
  standalone?: boolean
}>()

const FILTERS = ['all', 'left', 'centre', 'right', 'unrated'] as const
type Filter = (typeof FILTERS)[number]
const filter = ref<Filter>('all')

function matching(value: Filter) {
  const sources = props.sources ?? []
  if (value === 'all') return sources
  if (value === 'unrated') return sources.filter(s => !s.lean)
  return sources.filter(s => s.lean === value)
}

/** Only offer a filter that would show something. */
const tabs = computed(() =>
  FILTERS.map(value => ({ value, count: matching(value).length })).filter(
    tab => tab.value === 'all' || tab.count > 0
  )
)

const visible = computed(() => matching(filter.value))

/**
 * Who published first. The API orders sources by publication, so this is the
 * first entry that has a date at all.
 */
const firstId = computed(
  () => (props.sources ?? []).find(s => s.article.published_at)?.article.id ?? null
)
</script>

<template>
  <section class="space-y-4">
    <div class="flex flex-wrap items-baseline justify-between gap-2">
      <h2
        v-if="standalone ?? true"
        class="text-xl font-semibold"
      >
        {{ $t('story.sources') }}
      </h2>
      <p class="text-xs text-muted">
        {{ $t('story.sourcesHint') }}
      </p>
    </div>

    <!-- A filter, not a verdict: each tab names a measured position and its
         count, and "no fög rating" is one of the choices rather than a
         residue left over after the real ones. -->
    <div
      class="flex flex-wrap gap-1"
      role="tablist"
    >
      <button
        v-for="tab in tabs"
        :key="tab.value"
        type="button"
        role="tab"
        :aria-selected="filter === tab.value"
        class="rounded-full border px-3 py-1 text-xs font-medium transition-colors"
        :class="filter === tab.value
          ? 'border-transparent bg-[var(--color-pine-900)] text-white'
          : 'border-default text-muted hover:text-default'"
        @click="filter = tab.value"
      >
        {{ tab.value === 'all' ? $t('story.allSources') : $t(`coverage.${tab.value}`) }}
        <span class="tabular-nums opacity-70">{{ tab.count }}</span>
      </button>
    </div>

    <ul class="space-y-3">
      <SourceRow
        v-for="source in visible"
        :key="source.article.id"
        :source="source"
        :first="source.article.id === firstId"
      />
    </ul>
  </section>
</template>
