<script setup lang="ts">
import type { OutletRead, StoryCommentaryRead, StorySource, SynthesisRead } from '~/client'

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
  /** Topically related non-coverage. Counted nowhere; see `Entry.commentary`. */
  commentary?: StoryCommentaryRead[]
  /** Absent while the synthesis is still pending -- cards then show the
      newsroom's own reporting with no "Unsere Einordnung" section. */
  synthesis?: SynthesisRead | null
  outlets: OutletRead[]
}>()

const sources = computed(() => props.sources ?? [])

/**
 * A commentary link, reshaped into the same `StorySource` the cards already
 * render, so one card component serves both. The coverage-only fields are
 * deliberately empty: `more_from_newsroom` and the syndication lists exist to
 * make a newsroom's *reporting* legible as one voice, and this is not reporting.
 */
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

const commentaries = computed(() =>
  (props.commentary ?? []).map(asEntry).filter((e): e is Entry => e !== null)
)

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
  /**
   * A piece about the story's subject that is not a report of its event.
   *
   * It renders in the same column as the coverage, marked, because the reader
   * should be able to see that this choice is less about getting informed and
   * more about getting a perspective on the wider subject (CLAUDE.md 1.4). It is
   * deliberately excluded from the column's count: the gate counts coverage, the
   * page prints both counts as its transparency feature, and a commentary must
   * not move either number (CLAUDE.md 6).
   */
  commentary?: boolean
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

/**
 * Quality as a share of its own study's scale, never the raw number.
 *
 * Two studies back the score on two ranges, so comparing raw values ranked
 * Corriere del Ticino's 5.5 (of 10) against Blick's 50 (of 100) and put it last
 * among the rated outlets every time -- when 5.5 of 10 is 55%, above Blick.
 */
function qualityOf(entry: Entry): number | null {
  return qualityShare(qualityRating(entry.source.outlet.ratings))
}

function publishedAt(entry: Entry): number {
  return entry.article.published_at ? Date.parse(entry.article.published_at) : 0
}

/**
 * The reader's own source filter, applied as an ordering rather than a cut.
 *
 * Sources that fail it are dimmed and sorted to the bottom of their column, not
 * removed. A product whose thesis is that you should read across your bubble
 * cannot ship a control that deletes sources from the page -- the reader still
 * sees that the source exists, who owns it, and that their own setting pushed
 * it down. It also keeps every column's newsroom count honest: the counts beside
 * the column headings, the sidebar and the story gate all keep meaning the same
 * thing whether a filter is on or off.
 */
const { passes, active: filtersActive } = useSourceFilters()

function kept(entry: Entry): boolean {
  return passes(entry.source.outlet)
}

function entriesFor(matching: StorySource[]): Entry[] {
  const entries = matching.flatMap(entriesOf)
  const byRecency = (a: Entry, b: Entry) => publishedAt(b) - publishedAt(a)
  const byQuality = (a: Entry, b: Entry) => {
    const left = qualityOf(a)
    const right = qualityOf(b)
    if (left === null && right !== null) return 1
    if (right === null && left !== null) return -1
    if (left !== null && right !== null && left !== right) return right - left
    return byRecency(a, b)
  }
  const within = sort.value === 'recency' ? byRecency : byQuality
  return entries.sort((a, b) => {
    // The filter outranks the sort: a filtered-out source goes last in its
    // column whatever the chosen order, then the chosen order applies within
    // each of the two groups.
    const left = kept(a)
    const right = kept(b)
    if (left !== right) return left ? -1 : 1
    return within(a, b)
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

/**
 * Five bands, left to right (CLAUDE.md 1.4). Three put eight of eleven tracked
 * outlets in the middle column, which flattened the lens exactly where Swiss
 * media differ. Unrated outlets keep their own strip below rather than becoming
 * a sixth column: folding them into the middle would invent a position fög never
 * measured.
 */
const POSITION_ORDER = ['very_left', 'left', 'centre', 'right', 'very_right'] as const
const positionColumns = computed(() =>
  POSITION_ORDER.map(key => ({
    key,
    entries: entriesFor(sources.value.filter(s => s.lean === key)),
    commentary: commentaries.value.filter(e => e.source.lean === key)
  }))
)
const unrated = computed(() => entriesFor(sources.value.filter(s => !s.lean)))
const unratedCommentary = computed(() => commentaries.value.filter(e => !e.source.lean))

const REGION_ORDER = ['de', 'fr', 'it'] as const
const regionColumns = computed(() =>
  REGION_ORDER.map(key => ({
    key,
    entries: entriesFor(sources.value.filter(s => s.outlet.language === key)),
    commentary: commentaries.value.filter(e => e.source.outlet.language === key)
  }))
)

const POSITION_TONE: Record<string, string> = {
  very_left: 'var(--color-lean-very-left)',
  left: 'var(--color-lean-left)',
  centre: 'var(--color-lean-centre)',
  right: 'var(--color-lean-right)',
  very_right: 'var(--color-lean-very-right)'
}
</script>

<template>
  <div class="space-y-4">
    <div class="flex flex-wrap items-center justify-end gap-x-3 gap-y-2 text-xs">
      <SourceFilterMenu class="mr-auto" />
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
      class="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5"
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
        <BubbleCardList
          :entries="[...column.entries, ...column.commentary]"
          :perspective-by-slug="perspectiveBySlug"
          :claims-for="claimsFor"
          :outlets="outlets"
          :first-id="firstId"
          :dimmed="kept"
        />
        <p
          v-if="!column.entries.length && !column.commentary.length"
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
        <BubbleCardList
          :entries="[...unrated, ...unratedCommentary]"
          :perspective-by-slug="perspectiveBySlug"
          :claims-for="claimsFor"
          :outlets="outlets"
          :first-id="firstId"
          :dimmed="kept"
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
        <BubbleCardList
          :entries="[...column.entries, ...column.commentary]"
          :perspective-by-slug="perspectiveBySlug"
          :claims-for="claimsFor"
          :outlets="outlets"
          :first-id="firstId"
          :dimmed="kept"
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

    <p
      v-if="filtersActive"
      class="rounded-lg border border-dashed border-default px-3 py-2 text-xs text-muted"
    >
      {{ $t('filters.reordered') }}
    </p>

    <p class="border-l-2 border-default pl-3 text-xs text-muted">
      {{ $t('story.noVerdict') }}
    </p>
  </div>
</template>
