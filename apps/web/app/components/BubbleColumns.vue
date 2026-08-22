<script setup lang="ts">
import type { OutletRead, StorySource, SynthesisRead } from '~/client'

/**
 * Every source, in three columns -- one lens per tab.
 *
 * The Politik-Bubble asks whether the framing splits along political lines;
 * the Sprach-Bubble asks whether it splits along the language border, which is
 * the dimension no competitor offers at all (CLAUDE.md 1.1). Both show the
 * same cards, one per counted newsroom -- only the grouping changes, so
 * switching tabs costs nothing to trust.
 *
 * Columns are a filter, never a verdict: a column's label is either the fög
 * bucket with its citation two clicks away, or a language, and "no fög
 * rating" / "no coverage" are stated rather than hidden.
 */
const props = defineProps<{
  lens: 'position' | 'region'
  sources: StorySource[]
  /** Absent while the synthesis is still pending -- cards then show the
      newsroom's own reporting with no "Unsere Einordnung" section. */
  synthesis?: SynthesisRead | null
  outlets: OutletRead[]
}>()

const sources = computed(() => props.sources ?? [])

/**
 * One entry per article, not per newsroom.
 *
 * A newsroom that covered the story twice gets two cards: the second piece is
 * genuinely more reporting and deserves its own headline, abstract and link.
 * Syndicated copies are deliberately *not* flattened -- same text under
 * another masthead is not additional coverage, and showing it as a second card
 * would manufacture exactly the plurality this product exists to expose
 * (CLAUDE.md 1.2).
 *
 * The newsroom grouping still comes from the API, so the sidebar's newsroom
 * counts and the story gate stay untouched; this only decides how many cards
 * a group renders.
 */
type Entry = {
  source: StorySource
  article: NonNullable<StorySource['article']>
  key: string
}

function entriesOf(source: StorySource): Entry[] {
  const own = [source.article, ...(source.more_from_newsroom ?? [])]
  return own
    .filter((article): article is NonNullable<StorySource['article']> => Boolean(article))
    .map(article => ({ source, article, key: String(article.id) }))
}

/**
 * How the cards inside a column are ordered.
 *
 * Quality first by default, which is a product decision rather than a
 * convenience: unbubble exists partly to reward deeply reported journalism
 * (CLAUDE.md 1.3), and ordering by recency alone puts whoever republished an
 * agency take most recently at the top of every column. Recency stays one
 * click away, because on a breaking story it is the more useful order.
 *
 * Outlets the Jahrbuch does not rate -- SRF, RTS, RSI -- sort after the rated
 * ones under "quality" rather than being treated as zero. A missing score is
 * an absence in our data, not a low mark, and ranking the public broadcaster
 * last on a number nobody published about it would be exactly the unsourced
 * judgement this product refuses to make. Within the unrated group, and on
 * every tie, the newer article comes first.
 */
const SORTS = ['quality', 'recency'] as const
type Sort = (typeof SORTS)[number]
const sort = ref<Sort>('quality')

function qualityOf(entry: Entry): number | null {
  const rating = entry.source.outlet.ratings?.find(r => r.dimension === 'quality')
  return rating?.value ?? null
}

function publishedAt(entry: Entry): number {
  return entry.article.published_at ? Date.parse(entry.article.published_at) : 0
}

function entriesFor(matching: StorySource[]): Entry[] {
  const entries = matching.flatMap(entriesOf)
  if (sort.value === 'recency') {
    return entries.sort((a, b) => publishedAt(b) - publishedAt(a))
  }
  return entries.sort((a, b) => {
    const left = qualityOf(a)
    const right = qualityOf(b)
    if (left === null && right !== null) return 1
    if (right === null && left !== null) return -1
    if (left !== null && right !== null && left !== right) return right - left
    return publishedAt(b) - publishedAt(a)
  })
}

const perspectiveBySlug = computed(() =>
  Object.fromEntries((props.synthesis?.perspectives ?? []).map(p => [p.outlet_slug, p]))
)

/**
 * Claims worth showing: the ones that distinguish this newsroom from the
 * others. A claim every covering newsroom made is a shared fact, and the
 * overview already says it -- repeating it under every card said nothing
 * about framing, which is the only thing this section is for.
 */
const distinctive = computed(() => {
  const covering = props.synthesis?.perspectives?.length ?? 0
  if (covering < 2) return []
  return (props.synthesis?.claims ?? []).filter((claim) => {
    const backing = (claim.outlet_slugs ?? []).length
    return backing > 0 && backing < covering
  })
})

function claimsFor(slug: string) {
  return distinctive.value.filter(c => (c.outlet_slugs ?? []).includes(slug))
}

/** Who published first, across every source regardless of column. */
/** Who published first -- independent of how the columns happen to be sorted. */
const firstId = computed(() => {
  const dated = sources.value
    .flatMap(entriesOf)
    .filter(entry => entry.article.published_at)
    .sort((a, b) => publishedAt(a) - publishedAt(b))
  return dated.length ? dated[0]!.article.id : null
})

const POSITION_ORDER = ['left', 'centre', 'right'] as const
const positionColumns = computed(() =>
  POSITION_ORDER.map(key => ({
    key,
    entries: entriesFor(sources.value.filter(s => s.lean === key))
  }))
)
const unrated = computed(() => entriesFor(sources.value.filter(s => !s.lean)))

const REGION_ORDER = ['de', 'fr', 'it'] as const
const regionColumns = computed(() =>
  REGION_ORDER.map(key => ({
    key,
    entries: entriesFor(sources.value.filter(s => s.outlet.language === key))
  }))
)

const POSITION_TONE: Record<string, string> = {
  left: 'var(--color-lean-left)',
  centre: 'var(--color-lean-centre)',
  right: 'var(--color-lean-right)'
}
</script>

<template>
  <div class="space-y-4">
    <div class="flex items-center justify-end gap-1 text-xs">
      <span class="text-muted">{{ $t('story.sortBy') }}</span>
      <button
        v-for="option in SORTS"
        :key="option"
        type="button"
        class="rounded-full px-2.5 py-1 font-medium transition-colors"
        :class="sort === option
          ? 'bg-[var(--color-pine-900)] text-white'
          : 'text-muted hover:text-default'"
        :aria-pressed="sort === option"
        @click="sort = option"
      >
        {{ $t(`story.sort_${option}`) }}
      </button>
    </div>

    <div
      v-if="lens === 'position'"
      class="grid grid-cols-1 gap-3 md:grid-cols-3"
    >
      <div
        v-for="column in positionColumns"
        :key="column.key"
        class="space-y-2"
      >
        <div
          class="flex items-center gap-1.5 border-b-2 pb-1.5"
          :style="{ borderColor: POSITION_TONE[column.key] }"
        >
          <span class="text-sm font-semibold">{{ $t(`coverage.${column.key}`) }}</span>
          <span class="tabular-nums text-xs text-muted">{{ column.entries.length }}</span>
        </div>
        <BubbleCard
          v-for="entry in column.entries"
          :key="entry.key"
          :source="entry.source"
          :article="entry.article"
          :perspective="perspectiveBySlug[entry.source.outlet.slug]"
          :claims="claimsFor(entry.source.outlet.slug)"
          :outlets="outlets"
          :first="entry.article.id === firstId"
        />
        <p
          v-if="!column.entries.length"
          class="rounded-lg border border-dashed border-default p-3 text-xs text-muted"
        >
          {{ $t('story.noPerspectiveHere') }}
        </p>
      </div>
    </div>

    <!-- Unrated outlets get their own strip rather than a column, so the
         three columns keep meaning "left / centre / right" -- but they are
         shown, never folded into the middle, which would invent a position
         fög never measured. -->
    <div
      v-if="lens === 'position' && unrated.length"
      class="space-y-2 rounded-lg border border-dashed border-default p-3"
    >
      <p class="eyebrow">
        {{ $t('coverage.unrated') }}
      </p>
      <div class="grid grid-cols-1 gap-3 md:grid-cols-3">
        <BubbleCard
          v-for="entry in unrated"
          :key="entry.key"
          :source="entry.source"
          :article="entry.article"
          :perspective="perspectiveBySlug[entry.source.outlet.slug]"
          :claims="claimsFor(entry.source.outlet.slug)"
          :outlets="outlets"
          :first="entry.article.id === firstId"
        />
      </div>
    </div>

    <div
      v-if="lens === 'region'"
      class="grid grid-cols-1 gap-3 md:grid-cols-3"
    >
      <div
        v-for="column in regionColumns"
        :key="column.key"
        class="space-y-2"
      >
        <div class="flex items-center gap-1.5 border-b-2 border-[var(--color-pine-600)] pb-1.5">
          <span class="text-sm font-semibold">{{ $t('coverage.region_' + column.key) }}</span>
          <span class="tabular-nums text-xs text-muted">{{ column.entries.length }}</span>
        </div>
        <BubbleCard
          v-for="entry in column.entries"
          :key="entry.key"
          :source="entry.source"
          :article="entry.article"
          :perspective="perspectiveBySlug[entry.source.outlet.slug]"
          :claims="claimsFor(entry.source.outlet.slug)"
          :outlets="outlets"
          :first="entry.article.id === firstId"
        />
        <!-- A silent region is exactly the fact this product exists to
             surface (CLAUDE.md 1.2), so it is stated, not left blank. -->
        <p
          v-if="!column.entries.length"
          class="rounded-lg border border-dashed border-default p-3 text-xs text-muted"
        >
          {{ $t('story.noCoverageHere') }}
        </p>
      </div>
    </div>

    <p class="border-l-2 border-default pl-3 text-xs text-muted">
      {{ $t('story.noVerdict') }}
    </p>
  </div>
</template>
