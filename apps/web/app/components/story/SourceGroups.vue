<script setup lang="ts">
import { onKeyStroke } from '@vueuse/core'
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

const tablist = ref<HTMLElement | null>(null)

/**
 * Arrow keys across the lens switch.
 *
 * The row declares `role="tablist"` and `role="tab"`, which promises the
 * WAI-ARIA tab pattern: arrow keys move between the tabs, Home and End jump to
 * the ends, and only the selected tab is a tab stop. Only clicks were handled,
 * so a keyboard reader met three separate tab stops and no arrow keys -- the
 * roles were announcing behaviour the component did not actually have.
 *
 * Scoped to the tablist element rather than the window, so these keys keep
 * their ordinary meaning everywhere else on the page.
 */
function selectLens(index: number) {
  const next = (index + LENSES.length) % LENSES.length
  lens.value = LENSES[next]!
  // Focus follows selection in this pattern, and the button has to exist in its
  // new state before it can take focus.
  nextTick(() => {
    tablist.value?.querySelectorAll<HTMLButtonElement>('[role="tab"]')[next]?.focus()
  })
}

onKeyStroke(['ArrowLeft', 'ArrowRight', 'Home', 'End'], (event) => {
  event.preventDefault()
  const current = LENSES.indexOf(lens.value)
  if (event.key === 'Home') selectLens(0)
  else if (event.key === 'End') selectLens(LENSES.length - 1)
  else selectLens(current + (event.key === 'ArrowRight' ? 1 : -1))
}, { target: tablist })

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

function build(key: string, label: string, candidates: Entry[], gap = false): Group {
  const shown = ordered(candidates)
  return {
    key,
    label,
    entries: shown,
    newsrooms: newsroomNames(shown),
    outlets: outletsOf(shown),
    gap
  }
}

const groups = computed<Group[]>(() => {
  if (lens.value === 'time') {
    return [build('all', t('story.chronological'), all.value)]
  }
  if (lens.value === 'region') {
    return (['de', 'fr', 'it'] as const).map(code =>
      build(code, t(`coverage.region_${code}`), all.value.filter(e => e.source.outlet.language === code))
    )
  }
  const flags = props.flags ?? []
  return (['left', 'centre', 'right', 'unmeasured'] as OutletZone[]).flatMap((key) => {
    const candidates = all.value.filter(e => outletZone(e.source.outlet) === key)
    const gap = key === 'left'
      ? flags.includes('left_absent') || flags.includes('for_the_left')
      : key === 'right'
        ? flags.includes('right_absent') || flags.includes('for_the_right')
        : false
    // An empty group is a row only where the emptiness is a statement: the
    // two sides when the server flagged them. An empty «unmeasured» or an
    // empty centre says nothing and takes no room.
    if (!candidates.length && !gap) return []
    return [build(key, key === 'unmeasured' ? t('spectrum.unmeasured') : t(`coverage.${key}`), candidates, gap)]
  })
})

type Perspective = NonNullable<SynthesisRead['perspectives']>[number]

const perspectiveBySlug = computed<Record<string, Perspective>>(() =>
  Object.fromEntries((props.synthesis?.perspectives ?? []).map(p => [p.outlet_slug, p]))
)

/** Outlet slug -> newsroom id, for every masthead this story knows. */
const newsroomOf = computed<Record<string, string>>(() => {
  const out: Record<string, string> = {}
  for (const outlet of props.outlets ?? []) out[outlet.slug] = outlet.newsroom?.id ?? outlet.id
  for (const source of sources.value) out[source.outlet.slug] = source.newsroom.id
  return out
})

/**
 * The reading for an entry: written per *newsroom* by Stage 2, keyed by the
 * masthead the model saw. Blick's row carried no reading because the
 * paragraph was filed under `blick-romandie`, the same desk's other
 * masthead. So: the article's own masthead first, then the row's, then any
 * masthead of the same newsroom.
 */
function perspectiveFor(entry: Entry): Perspective | undefined {
  const own = entry.article.outlet?.slug
  const direct = (own && perspectiveBySlug.value[own]) || perspectiveBySlug.value[entry.source.outlet.slug]
  if (direct) return direct
  const newsroom = entry.source.newsroom.id
  return Object.values(perspectiveBySlug.value).find(p => newsroomOf.value[p.outlet_slug] === newsroom)
}

/**
 * The reading is written once per newsroom, so it is shown once per newsroom
 * in a group -- on its first row -- and later rows of the same desk carry a
 * note instead. Repeating the identical paragraph under two Tages-Anzeiger
 * articles read as a per-article verdict that had been copied.
 */
function rows(group: Group): { entry: Entry, perspective?: Perspective, followUp: boolean }[] {
  const seen = new Set<string>()
  return group.entries.map((entry) => {
    if (entry.commentary) return { entry, followUp: false }
    const newsroom = entry.source.newsroom.id
    const followUp = seen.has(newsroom)
    seen.add(newsroom)
    return { entry, perspective: followUp ? undefined : perspectiveFor(entry), followUp }
  })
}

/** Who published first, across every source regardless of grouping. */
const firstId = computed(() => {
  const dated = sources.value.flatMap(entriesOf).filter(e => e.article.published_at)
  dated.sort((a, b) => publishedAt(a) - publishedAt(b))
  return dated[0]?.article.id ?? null
})

// No fold. Five-then-«show more» hid Blick -- the lowest-rated title sorts
// last -- under a margin that still said «7 Redaktionen», and the page
// looked as if it could not count (owner, 2026-09-07). A list shows its list.
</script>

<template>
  <section class="space-y-0">
    <!-- The head: the rubric, then two controls that look like what they
         are -- a segmented switch for the lens, a button for the filter. The
         count and sort note that used to sit between them said what the
         page already says twice. -->
    <header class="section-bar flex flex-wrap items-center gap-x-4 gap-y-3 pt-3 pb-4">
      <h2 class="section-tag">
        {{ $t('story.articles') }}
      </h2>
      <!-- On a phone the switch takes the full row with three equal
           segments and the filter button drops beneath it; from sm up both
           sit right-aligned on the head line. -->
      <div class="flex w-full flex-wrap items-center gap-3 sm:ml-auto sm:w-auto">
        <div
          ref="tablist"
          class="flex w-full border border-ink-950 text-[12.5px] font-medium sm:inline-flex sm:w-auto"
          role="tablist"
          :aria-label="$t('story.sortBy')"
        >
          <button
            v-for="(option, index) in LENSES"
            :id="`source-lens-${option}`"
            :key="option"
            type="button"
            role="tab"
            class="flex-1 whitespace-nowrap px-2 py-1.5 transition-colors sm:flex-none sm:px-3"
            :class="[
              index ? 'border-l border-ink-950' : '',
              lens === option ? 'bg-ink-950 text-[var(--color-paper)]' : 'text-default hover:bg-[var(--color-paper-2)]'
            ]"
            :aria-selected="lens === option"
            :aria-controls="`source-groups-${option}`"
            :tabindex="lens === option ? 0 : -1"
            @click="lens = option"
          >
            {{ $t(`story.lens_${option}`) }}
          </button>
        </div>
        <SourceFilterMenu />
      </div>
    </header>

    <div
      :id="`source-groups-${lens}`"
      role="tabpanel"
      :aria-labelledby="`source-lens-${lens}`"
      tabindex="0"
    >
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
              v-for="row in rows(group)"
              :key="row.entry.key"
              :class="passes(row.entry.source.outlet) ? '' : 'opacity-45 transition-opacity hover:opacity-100'"
            >
              <SourceEntry
                :source="row.entry.source"
                :article="row.entry.article"
                :perspective="row.perspective"
                :outlets="outlets"
                :show="lens === 'position' ? 'region' : lens === 'region' ? 'position' : 'both'"
                :first="!row.entry.commentary && row.entry.article.id === firstId"
                :commentary="row.entry.commentary"
                :follow-up="row.followUp"
              />
            </div>
          </template>
          <p
            v-else
            class="py-5 text-[13.5px] italic text-muted"
          >
            {{ lens === 'region' ? $t('story.noCoverageHere') : $t('story.gapRowHint') }}
          </p>
        </div>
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
