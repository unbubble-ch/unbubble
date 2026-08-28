<script setup lang="ts">
import type { OutletRead, StoryCommentaryRead, StorySource, SynthesisRead } from '~/client'

/**
 * Every article of a story, as one list with a left margin that says which
 * group it belongs to -- by measured position, by language region, or in the
 * order they appeared. The three lenses sort the same list; nothing is hidden
 * by switching.
 *
 * This replaces the three side-by-side columns. Columns gave every story the
 * same width whether a side was empty or not, squeezed headlines into three
 * lines, and rendered the page's most important fact -- "nobody on the left
 * reported this" -- as an empty box that read like a rendering error. Here an
 * empty side is a single row with the marker, and it appears only when the
 * server's blind-spot predicate says the absence is a claim.
 *
 * Grouping by position follows the same three kinds of knowledge the Spectrum
 * draws: measured (fög value against the site's cut), classified without a
 * number (our own side, drawn hollow), and unmeasured (no rating at all). The
 * list and the instrument above it must not disagree, so both derive from the
 * rating in the same way.
 */
const props = defineProps<{
  sources: StorySource[]
  commentary?: StoryCommentaryRead[]
  synthesis?: SynthesisRead | null
  outlets: OutletRead[]
  /** `for_the_left` / `for_the_right` from the coverage flags. */
  flags?: readonly string[] | null
}>()

const { t } = useI18n()

type Entry = {
  source: StorySource
  article: NonNullable<StorySource['article']>
  key: string
  commentary?: boolean
}

type Lens = 'position' | 'region' | 'time'
const LENSES: Lens[] = ['position', 'region', 'time']
const lens = ref<Lens>('position')

const sources = computed(() => props.sources ?? [])

function asEntry(link: StoryCommentaryRead): Entry | null {
  if (!link.article) return null
  return {
    source: {
      newsroom: link.newsroom,
      outlet: link.outlet,
      lean: link.lean,
      article: link.article,
      more_from_newsroom: [],
      syndicated_copies: [],
      republished_as: []
    } as StorySource,
    article: link.article,
    key: `commentary:${link.article.id}`,
    commentary: true
  }
}

function entriesOf(source: StorySource): Entry[] {
  const own = [source.article, ...(source.more_from_newsroom ?? [])]
  return own
    .filter((article): article is NonNullable<StorySource['article']> => Boolean(article))
    .map(article => ({ source, article, key: String(article.id) }))
}

const all = computed<Entry[]>(() => [
  ...sources.value.flatMap(entriesOf),
  ...(props.commentary ?? []).map(asEntry).filter((e): e is Entry => e !== null)
])

/** The reader's own source filter, applied as an ordering rather than a cut. */
const { passes, active: filtersActive } = useSourceFilters()

function publishedAt(entry: Entry): number {
  return entry.article.published_at ? Date.parse(entry.article.published_at) : 0
}

/**
 * Quality first, recency second -- unbubble exists partly to reward deeply
 * reported journalism (CLAUDE.md 1.3). Unrated outlets sort after the rated,
 * never as zero. The chronological lens overrides this, naturally.
 */
function ordered(entries: Entry[]): Entry[] {
  const byRecency = (a: Entry, b: Entry) => publishedAt(b) - publishedAt(a)
  const byQuality = (a: Entry, b: Entry) => {
    const left = qualityShare(qualityRating(a.source.outlet.ratings))
    const right = qualityShare(qualityRating(b.source.outlet.ratings))
    if (left === null && right !== null) return 1
    if (right === null && left !== null) return -1
    if (left !== null && right !== null && left !== right) return right - left
    return byRecency(a, b)
  }
  const within = lens.value === 'time' ? (a: Entry, b: Entry) => publishedAt(a) - publishedAt(b) : byQuality
  return [...entries].sort((a, b) => {
    const l = passes(a.source.outlet)
    const r = passes(b.source.outlet)
    if (l !== r) return l ? -1 : 1
    return within(a, b)
  })
}

type PositionKey = 'left' | 'centre' | 'right' | 'unmeasured'

/** Which of the three kinds of knowledge we have about an outlet, and where it puts it. */
function positionOf(outlet: OutletRead): PositionKey {
  const rating = leanRating(outlet)
  if (rating?.value != null) {
    if (rating.value <= (outlet.lean_left_max ?? -15)) return 'left'
    if (rating.value >= (outlet.lean_right_min ?? 15)) return 'right'
    return 'centre'
  }
  if (rating?.side === 'left' || rating?.side === 'right' || rating?.side === 'centre') return rating.side
  return 'unmeasured'
}

interface Group {
  key: string
  label: string
  entries: Entry[]
  /** Distinct newsroom names, for the margin. */
  newsrooms: string[]
  /** Outlets in the group, for the small spectrum in the margin. */
  outlets: OutletRead[]
  /** A side nobody reported from, when the server says that is a claim. */
  gap?: boolean
}

function newsroomNames(entries: Entry[]): string[] {
  const seen = new Map<string, string>()
  for (const entry of entries) seen.set(entry.source.newsroom.id, entry.source.outlet.name)
  return [...seen.values()]
}

function outletsOf(entries: Entry[]): OutletRead[] {
  const seen = new Map<string, OutletRead>()
  for (const entry of entries) seen.set(entry.source.outlet.id, entry.source.outlet)
  return [...seen.values()]
}

const groups = computed<Group[]>(() => {
  if (lens.value === 'time') {
    const entries = ordered(all.value)
    return [{ key: 'all', label: t('story.chronological'), entries, newsrooms: newsroomNames(entries), outlets: outletsOf(entries) }]
  }
  if (lens.value === 'region') {
    return (['de', 'fr', 'it'] as const).map((code) => {
      const entries = ordered(all.value.filter(e => e.source.outlet.language === code))
      return { key: code, label: t(`coverage.region_${code}`), entries, newsrooms: newsroomNames(entries), outlets: outletsOf(entries) }
    })
  }
  const flags = props.flags ?? []
  return (['left', 'centre', 'right', 'unmeasured'] as PositionKey[]).flatMap((key) => {
    const entries = ordered(all.value.filter(e => positionOf(e.source.outlet) === key))
    const gap = key === 'left' ? flags.includes('for_the_left') : key === 'right' ? flags.includes('for_the_right') : false
    // An empty group is a row only where the emptiness is a statement: the
    // two sides when the server flagged them. An empty «unmeasured» or an
    // empty centre says nothing and takes no room.
    if (!entries.length && !gap) return []
    return [{
      key,
      label: key === 'unmeasured' ? t('spectrum.unmeasured') : t(`coverage.${key}`),
      entries,
      newsrooms: newsroomNames(entries),
      outlets: outletsOf(entries),
      gap
    }]
  })
})

const perspectiveBySlug = computed(() =>
  Object.fromEntries((props.synthesis?.perspectives ?? []).map(p => [p.outlet_slug, p]))
)

/** Who published first, across every source regardless of grouping. */
const firstId = computed(() => {
  const dated = sources.value.flatMap(entriesOf).filter(e => e.article.published_at)
  dated.sort((a, b) => publishedAt(a) - publishedAt(b))
  return dated[0]?.article.id ?? null
})

/** Show five per group, then the rest on request; commentary is never what gets cut. */
const INITIAL = 5
const expanded = ref<Record<string, boolean>>({})
watch(lens, () => {
  expanded.value = {}
})
function visible(group: Group): Entry[] {
  if (expanded.value[group.key]) return group.entries
  const coverage = group.entries.filter(e => !e.commentary)
  const commentary = group.entries.filter(e => e.commentary)
  return [...coverage.slice(0, INITIAL), ...commentary]
}
function hidden(group: Group): number {
  return Math.max(0, group.entries.filter(e => !e.commentary).length - INITIAL)
}

const total = computed(() => all.value.filter(e => !e.commentary).length)
</script>

<template>
  <section class="space-y-0">
    <header class="section-rule flex flex-wrap items-baseline gap-x-4 gap-y-2 pt-4 pb-3">
      <h2 class="text-[13px] font-semibold uppercase tracking-[0.08em]">
        {{ $t('story.articles') }}
      </h2>
      <p class="text-[13px] text-muted">
        {{ $t('story.articleCount', { n: total }, total) }} · {{ $t('story.sortedByQuality') }}
      </p>
      <div class="ml-auto flex items-center gap-3">
        <SourceFilterMenu />
        <div
          class="flex text-[13px]"
          role="tablist"
        >
          <button
            v-for="option in LENSES"
            :key="option"
            type="button"
            role="tab"
            class="border px-2.5 py-1 transition-colors"
            :class="lens === option ? 'border-ink-950 text-default' : 'border-transparent text-muted hover:text-default'"
            :aria-selected="lens === option"
            @click="lens = option"
          >
            {{ $t(`story.lens_${option}`) }}
          </button>
        </div>
      </div>
    </header>

    <div
      v-for="group in groups"
      :key="group.key"
      class="grid gap-x-8 border-t border-default py-4 md:grid-cols-[180px_minmax(0,1fr)]"
    >
      <!-- The margin: what this group is, who is in it, and its share of the axis. -->
      <div class="pt-5 text-[13px] text-muted">
        <p class="font-semibold text-default">
          {{ group.label }}<span
            v-if="group.entries.length"
            class="font-normal text-muted"
          > · {{ $t('story.newsroomCount', { n: group.newsrooms.length }, group.newsrooms.length) }}</span>
        </p>
        <p
          v-if="group.newsrooms.length"
          class="mt-1"
        >
          {{ group.newsrooms.join(', ') }}
        </p>
        <p
          v-else-if="group.gap"
          class="mt-1"
        >
          <mark>{{ $t('story.noneOnSide', { side: $t(`spectrum.${group.key}`) }) }}</mark>
        </p>
        <LeanDots
          v-if="lens === 'position' && group.key !== 'unmeasured'"
          class="mt-3 max-w-[160px]"
          :outlets="group.outlets"
          :flags="group.gap ? [group.key === 'left' ? 'for_the_left' : 'for_the_right'] : []"
          size="sm"
        />
      </div>

      <div class="divide-y divide-default">
        <template v-if="group.entries.length">
          <div
            v-for="entry in visible(group)"
            :key="entry.key"
            :class="passes(entry.source.outlet) ? '' : 'opacity-45 transition-opacity hover:opacity-100'"
          >
            <SourceEntry
              :source="entry.source"
              :article="entry.article"
              :perspective="entry.commentary ? undefined : perspectiveBySlug[entry.source.outlet.slug]"
              :outlets="outlets"
              :show="lens === 'position' ? 'region' : lens === 'region' ? 'position' : 'both'"
              :first="!entry.commentary && entry.article.id === firstId"
              :commentary="entry.commentary"
            />
          </div>
          <button
            v-if="hidden(group) && !expanded[group.key]"
            type="button"
            class="w-full py-3 text-left text-[13px] text-muted hover:text-default"
            @click="expanded[group.key] = true"
          >
            + {{ $t('story.showMoreArticles', { count: hidden(group) }, hidden(group)) }}
          </button>
        </template>
        <p
          v-else
          class="py-5 text-[13.5px] italic text-muted"
        >
          {{ lens === 'region' ? $t('story.noCoverageHere') : $t('story.gapRowHint') }}
        </p>
      </div>
    </div>

    <p
      v-if="filtersActive"
      class="border-t border-default py-3 text-xs text-muted"
    >
      {{ $t('filters.reordered') }}
    </p>
  </section>
</template>
