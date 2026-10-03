<script setup lang="ts">
import { outletZone, type OutletZone } from '#shared/domain/spectrum'
import { qualityRating, qualityShare } from '#shared/domain/quality'
import { isBlindSpot } from '#shared/domain/flags'
import { LANGUAGES } from '#shared/domain/locales'
import { onKeyStroke } from '@vueuse/core'
import type { OutletRead, StoryDetail } from '~/client'
import { mastheadsOf, type StoryMember } from '~/composables/useStoryMembers'
import { sourceAnchor } from '#shared/domain/story'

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
 * number (our own side), and unmeasured (no rating at all). The list and the
 * instrument above it must not disagree, so both derive from the rating in the
 * same way.
 */
const props = defineProps<{ story: StoryDetail }>()

const { t } = useI18n()

const {
  members, publishedAt, firstReport, firstReporterId, perspectiveFor
} = useStoryMembers(toRef(props, 'story'))
/** When the first report appeared: a commentary older than that says so. */
const storyStart = computed(() => firstReport.value?.article.published_at ?? null)

type Lens = 'position' | 'region' | 'time'
const LENSES: Lens[] = ['position', 'region', 'time']
const lens = ref<Lens>('position')
watch(lens, value => track('lens-change', { lens: value }))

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

/** The reader's own source filter, applied as an ordering rather than a cut. */
const { passes, active: filtersActive } = useSourceFilters()

/**
 * Quality first, recency second -- unbubble exists partly to reward deeply
 * reported journalism (docs/product.md 1.3). Unrated outlets sort after the rated,
 * never as zero. The chronological lens overrides this, naturally.
 */
function ordered(entries: StoryMember[]): StoryMember[] {
  const byRecency = (a: StoryMember, b: StoryMember) => publishedAt(b) - publishedAt(a)
  const byQuality = (a: StoryMember, b: StoryMember) => {
    const left = qualityShare(qualityRating(a.source.outlet.ratings))
    const right = qualityShare(qualityRating(b.source.outlet.ratings))
    if (left === null && right !== null) return 1
    if (right === null && left !== null) return -1
    if (left !== null && right !== null && left !== right) return right - left
    return byRecency(a, b)
  }
  const within = lens.value === 'time' ? (a: StoryMember, b: StoryMember) => publishedAt(a) - publishedAt(b) : byQuality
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
  entries: StoryMember[]
  /** Distinct newsroom names, for the margin. */
  newsrooms: string[]
  /** Outlets in the group, for the small spectrum in the margin. */
  outlets: OutletRead[]
  /** A side nobody reported from, when the server says that is a claim. */
  gap?: boolean
}

function newsroomNames(entries: StoryMember[]): string[] {
  const seen = new Map<string, string>()
  for (const entry of entries) seen.set(entry.source.newsroom.id, entry.source.outlet.name)
  return [...seen.values()]
}

function outletsOf(entries: StoryMember[]): OutletRead[] {
  const seen = new Map<string, OutletRead>()
  for (const entry of entries) seen.set(entry.source.outlet.id, entry.source.outlet)
  return [...seen.values()]
}

function build(key: string, label: string, candidates: StoryMember[], gap = false): Group {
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
    return [build('all', t('story.chronological'), members.value)]
  }
  if (lens.value === 'region') {
    return LANGUAGES.map(code =>
      build(code, t(`coverage.region_${code}`), members.value.filter(e => e.source.outlet.language === code))
    )
  }
  const flags = props.story.coverage?.flags ?? []
  return (['left', 'centre', 'right', 'unmeasured'] as OutletZone[]).flatMap((key) => {
    const candidates = members.value.filter(e => outletZone(e.source.outlet) === key)
    const gap = (key === 'left' || key === 'right') && isBlindSpot(flags, key)
    // An empty group is a row only where the emptiness is a statement: the
    // two sides when the server flagged them. An empty «unmeasured» or an
    // empty centre says nothing and takes no room.
    if (!candidates.length && !gap) return []
    return [build(key, key === 'unmeasured' ? t('spectrum.unmeasured') : t(`coverage.${key}`), candidates, gap)]
  })
})

interface Desk {
  /** The article that leads the block: the newsroom's first report, else its commentary. */
  entry: StoryMember
  /** Further reports from the same newsroom, shown compactly under the lead. */
  more: StoryMember[]
  /** The newsroom's commentary on the subject, shown in the same block, tagged. */
  commentaries: StoryMember[]
  /** unbubble's one reading of the newsroom's pieces, beside the whole desk. */
  perspective?: ReturnType<typeof perspectiveFor>
  /** Mastheads whose in-page anchor sits on this desk, for «Was auffällt». */
  anchors: string[]
}

/**
 * One block per newsroom, not one row per article.
 *
 * The reading is written once per newsroom, so the page used to show it on
 * the newsroom's first row and print a note on every later row of the same
 * desk saying the reading above applied. Three Blick rows separated by rules,
 * each with its own right-hand column, read as three verdicts of which two
 * were missing. Here the desk is the unit: the lead article, its further
 * pieces beneath it in a compact list, and one reading beside the whole
 * block, written from all of the newsroom's pieces (docs/decisions/0030).
 *
 * A newsroom's commentary belongs to the same block. It is a different kind
 * of piece -- tagged, never counted as coverage -- and the one reading covers
 * it too. Releases from before that carry a separate commentary card; the
 * block shows only one reading, the reports' where there is one.
 */
function desksOf(group: Group): Desk[] {
  const byNewsroom = new Map<string, Desk>()
  const out: Desk[] = []
  for (const entry of group.entries) {
    const newsroom = entry.source.newsroom.id
    let desk = byNewsroom.get(newsroom)
    if (!desk) {
      desk = { entry, more: [], commentaries: [], anchors: [] }
      byNewsroom.set(newsroom, desk)
      out.push(desk)
      if (entry.commentary) desk.commentaries.push(entry)
      continue
    }
    if (entry.commentary) {
      desk.commentaries.push(entry)
    } else if (desk.entry.commentary) {
      // A report leads a desk that a commentary happened to open; the
      // commentary already sits in `commentaries`.
      desk.entry = entry
    } else {
      desk.more.push(entry)
    }
  }
  for (const desk of out) desk.perspective = perspectiveFor(desk.entry)
  return out
}

/**
 * Every group's desks, with each masthead's anchor on the first desk that
 * holds one of its pieces. A masthead can sit in two desks -- a commentary
 * under its own Romandie masthead in one region, the same masthead's report
 * inside the parent desk in another -- and an id may exist only once.
 */
const deskGroups = computed(() => {
  const anchored = new Set<string>()
  return groups.value.map((group) => {
    const desks = desksOf(group)
    for (const desk of desks) {
      for (const member of [desk.entry, ...desk.more, ...desk.commentaries]) {
        for (const slug of mastheadsOf(member)) {
          if (anchored.has(slug)) continue
          anchored.add(slug)
          desk.anchors.push(slug)
        }
      }
    }
    return { group, desks }
  })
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
          class="flex w-full border border-ink-950 text-meta font-medium sm:inline-flex sm:w-auto"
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
              lens === option ? 'bg-ink-950 text-paper' : 'text-default hover:bg-paper-2'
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
        v-for="{ group, desks } in deskGroups"
        :key="group.key"
        class="grid gap-x-8 border-t border-default py-4 md:grid-cols-[180px_minmax(0,1fr)]"
      >
        <!-- The margin: what this group is, who is in it, and its share of the axis. -->
        <div class="pt-5 text-meta text-muted">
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
              v-for="desk in desks"
              :key="desk.entry.key"
              :class="passes(desk.entry.source.outlet) ? '' : 'opacity-45 transition-opacity hover:opacity-100'"
            >
              <!-- Where a name in «Was auffällt» lands. The page has no sticky
                   header to clear; the margin only keeps the block's first
                   line off the window's edge. -->
              <span
                v-for="slug in desk.anchors"
                :id="sourceAnchor(slug)"
                :key="slug"
                class="block scroll-mt-6"
              />
              <SourceEntry
                :source="desk.entry.source"
                :article="desk.entry.article"
                :more="desk.more.map(m => m.article)"
                :commentaries="desk.commentaries.filter(c => c !== desk.entry).map(c => c.article)"
                :perspective="desk.perspective"
                :show="lens === 'position' ? 'region' : lens === 'region' ? 'position' : 'both'"
                :first="!desk.entry.commentary && (desk.entry.article.id === firstReporterId || desk.more.some(m => m.article.id === firstReporterId))"
                :commentary="desk.entry.commentary"
                :story-start="storyStart"
              />
            </div>
          </template>
          <p
            v-else
            class="py-5 text-note italic text-muted"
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
