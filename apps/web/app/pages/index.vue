<script setup lang="ts">
import type { Locale } from '#shared/domain/locales'
import { talliedNewsrooms } from '#shared/domain/spectrum'
import { resolveHomePage, type ResolvedSection } from '#shared/domain/story'
import { getFrontPageQuery } from '~/client/@pinia/colada.gen'

/**
 * The front page. Structured like a newspaper, but ranked by *coverage* rather
 * than by editorial judgement — every section answers a factual question the
 * data can settle.
 *
 * Five blocks, along the two axes of the product (design study 2026-08-28):
 * the broadly covered stories; the political blind spots; the language
 * borders; the stories only one newsroom carried; and the latest. Under the
 * broad stories, a band of the subjects that keep producing stories
 * (docs/decisions/0032). Which
 * stories reach the page and which section each lands in is the API's
 * decision (`frontpage.py`, docs/decisions/0009); this file only decides how
 * the sections are grouped, ordered and drawn.
 */
const { t, te, locale } = useI18n()
const localePath = useLocalePath()
const { isStorySeen } = useReadMarks()

// No `per_section`: the server's per-section caps (frontpage.SECTION_CAPS)
// size the page to ~25-30 stories. The parameter remains an override ceiling
// for tools like /balance, not something the reader-facing page tunes.
const { data, isPending, error, refresh } = useQuery(
  () => transportIndependentQuery(getFrontPageQuery({ query: { lang: locale.value } }))
)

/**
 * The page with each card's outlets attached. The API serves every outlet once
 * beside the cards rather than inside each (`HomePage.outlets`); everything
 * below reads this, never `data` directly, so no tile can meet a bare slug.
 */
const page = computed(() => (data.value ? resolveHomePage(data.value) : undefined))

useSeoMeta({
  title: () => t('feed.title'),
  description: () => t('site.description')
})

/** A hero illustration is shown when one exists; the panel is one column
 * when it does not, rather than half of it showing a placeholder. */
const showLeadImage = computed(() => Boolean(page.value?.lead?.illustration_url))

/**
 * API section keys are snake_case; i18n keys are camelCase and predate them.
 * Mapped rather than renamed on either side: the API key is a stable contract
 * and the i18n keys are already translated in three files.
 */
const I18N_KEY: Record<string, string> = {
  for_the_left: 'forTheLeft',
  for_the_right: 'forTheRight',
  opinions: 'opinions',
  all_three_languages: 'allThree',
  region_de: 'regionDe',
  region_fr: 'regionFr',
  region_it: 'regionIt',
  unique_perspective: 'uniquePerspective',
  top: 'breaking',
  latest: 'latest'
}

function sectionKey(key: string): string {
  return I18N_KEY[key] ?? key
}

function hintFor(key: string): string | undefined {
  const candidate = `home.${sectionKey(key)}Hint`
  return te(candidate) ? t(candidate) : undefined
}

/**
 * Each block in the form its data asks for. The API's own `layout` hint
 * (spread rows) is the fallback for anything not named here.
 */
const LAYOUT: Record<string, 'feature' | 'spread' | 'trilingual' | 'voices' | 'rhythm'> = {
  top: 'feature',
  all_three_languages: 'trilingual',
  unique_perspective: 'voices',
  // Debates as full-width rows with the two poles named beside them: the
  // spread row was built for the section this one replaced and says exactly
  // what a debate is, who stands furthest apart.
  opinions: 'spread',
  // A steady 2-1-2-1 cadence: the classic one-line list read as an
  // afterthought, and the picture-led feature split looked wrong without
  // pictures -- which stay reserved for the lead and the broad block
  // (decision 2026-08-28). Order stays purely chronological.
  latest: 'rhythm'
}

/**
 * Publisher images on the broad block and on «Zuletzt». The latest list was
 * text-only by the 2026-08-28 decision and read as dull (owner, 2026-09-07);
 * the 2-1-2-1 rhythm carries pictures well -- pairs as cards, the wide row
 * with the picture beside the text. Still none on the blind spots, the
 * language block or the single voices, where the instruments are the point.
 */
const IMAGES: Record<string, boolean> = { top: true, latest: true }

const REGION_OF: Record<string, Locale> = { region_de: 'de', region_fr: 'fr', region_it: 'it' }

/**
 * The page's own order, independent of the order the API happened to send.
 * The single voices follow the broad stories directly -- the ink band breaks
 * the page early, and the contrast between "everyone covered this" and "one
 * newsroom did" is the first thing the page shows. Then the political blind
 * spots, then the language block, then the latest.
 */
const ORDER = [
  'top',
  'unique_perspective',
  'blind-spots',
  'opinions',
  'languages',
  'latest'
] as const

const PAIRED = ['for_the_left', 'for_the_right'] as const
const REGIONS = ['region_de', 'region_fr', 'region_it'] as const

type Section = ResolvedSection
interface Row { key: string, kind: 'single' | 'pair' | 'languages', sections: Section[], trilingual?: Section }

type SectionsByKey = Map<string, Section>

/** The two blind spots as one row. One column alone is not a comparison; it renders full width. */
function blindSpotRow(byKey: SectionsByKey): Row | null {
  const both = PAIRED.map(k => byKey.get(k)).filter((s): s is Section => Boolean(s))
  if (!both.length) return null
  return { key: 'blind-spots', kind: both.length === 2 ? 'pair' : 'single', sections: both }
}

/**
 * The language axis as one block: the stories that crossed all three borders,
 * then the three regions side by side, on one tinted ground.
 */
function languageRow(byKey: SectionsByKey): Row | null {
  const regions = REGIONS.map(k => byKey.get(k)).filter((s): s is Section => Boolean(s))
  const trilingual = byKey.get('all_three_languages')
  if (!regions.length && !trilingual) return null
  return { key: 'languages', kind: 'languages', sections: regions, trilingual }
}

/** The row a named block renders as, or nothing when the API sent no stories for it. */
function rowFor(key: (typeof ORDER)[number], byKey: SectionsByKey): Row | null {
  if (key === 'blind-spots') return blindSpotRow(byKey)
  if (key === 'languages') return languageRow(byKey)
  const section = byKey.get(key)
  return section ? { key, kind: 'single', sections: [section] } : null
}

const sectionRows = computed<Row[]>(() => {
  const sections = page.value?.sections ?? []
  const byKey = new Map(sections.map(s => [s.key, s]))
  const rows: Row[] = []
  for (const key of ORDER) {
    const row = rowFor(key, byKey)
    if (row) rows.push(row)
  }
  // Anything the API adds later still appears, after the known blocks.
  const known = new Set<string>([...ORDER, ...PAIRED, ...REGIONS, 'all_three_languages'])
  for (const section of sections) {
    if (!known.has(section.key)) rows.push({ key: section.key, kind: 'single', sections: [section] })
  }
  return rows
})

/**
 * The three region columns as one grid, so row n of every column sits on the
 * same line: heads on the first row, then story one of each region, and so on.
 * Three independent lists could never align, because headlines wrap.
 *
 * Only *complete* rows render. A row with a story under Deutschschweiz and
 * blanks under the other two shows two holes exactly the shape of missing
 * stories (owner's rule: no slot may look like it is waiting for content), so
 * the row count is the smallest column, and a region with nothing hides the
 * whole grid rather than standing as an empty column between full ones.
 */
const REGION_ROWS = 2
function regionRowCount(sections: Section[]): number {
  if (!sections.length) return 0
  return Math.min(REGION_ROWS, ...sections.map(s => s.stories?.length ?? 0))
}
function regionCells(sections: Section[]) {
  const cells: { key: string, section: Section, story: Section['stories'][number] }[] = []
  for (let row = 0; row < regionRowCount(sections); row++) {
    for (const section of sections) {
      cells.push({ key: `${section.key}-${row}`, section, story: section.stories[row]! })
    }
  }
  return cells
}

/**
 * How many stories one side of the blind-spot pair shows. When both sides
 * have stories, both show the smaller count: two columns of different length
 * read as one side missing a story, and equal counts keep the pair level.
 * What falls over the shared count waits for another day's rotation.
 *
 * When one side has none, that is the finding, and each side shows its own.
 * The old rule floored the shared count at one, so on 2026-10-05 both heads
 * said «1 Story» while the right column was empty and the left one hid its
 * second story.
 */
function sideCount(sections: Section[], section: Section): number {
  const lengths = sections.map(s => s.stories?.length ?? 0)
  const own = section.stories?.length ?? 0
  return lengths.every(n => n > 0) ? Math.min(...lengths) : own
}

/** Grid rows the pair takes: the longest side's shown count, at least one for the empty line. */
function pairRows(sections: Section[]): number {
  return Math.max(1, ...sections.map(s => sideCount(sections, s)))
}

/**
 * The pair's cells, row-major, so both columns share every grid row. A side
 * with fewer stories gets blank cells, so the grid never wraps a story into
 * the other side's column; an empty side says so in its first cell.
 */
function pairCells(sections: Section[]) {
  const rows = pairRows(sections)
  const cells: {
    key: string
    story: Section['stories'][number] | null
    empty: boolean
    column: number
    last: boolean
  }[] = []
  for (let row = 0; row < rows; row++) {
    for (const [column, section] of sections.entries()) {
      const shown = sideCount(sections, section)
      const story = row < shown ? section.stories?.[row] ?? null : null
      cells.push({
        key: `${section.key}-${row}`,
        story,
        empty: shown === 0 && row === 0,
        column,
        last: row === rows - 1
      })
    }
  }
  return cells
}

/** Classes with something in them, in a fixed order so the row is stable. */
const BALANCE_ORDER = ['all_sides', 'left_lean', 'right_lean', 'left_only', 'right_only', 'centre_only', 'unrated'] as const

const balanceRows = computed(() =>
  BALANCE_ORDER
    .map(key => ({ key, count: page.value?.balance?.[key] ?? 0 }))
    .filter(row => row.count > 0)
)

/**
 * Everything below the lead is server-rendered as usual but hydrated only as
 * it nears the viewport. Hydrating all forty tiles at once was one main-thread
 * task of about 0.4 s on a phone-speed CPU, most of the page's blocking time,
 * for tiles the reader had not reached (docs/evaluations/
 * 2026-10-02-mobile-page-speed.md). The layout copy a screen width hides (the
 * phone and desktop grids of the blind spots and regions) is never hydrated
 * at all. Until a tile hydrates its links are plain links and still work.
 *
 * The margin is there so a tile hydrates before it scrolls in: its read mark
 * (`useReadMarks`) only appears once it has, and should not flip from black
 * to grey under the reader's eyes.
 */
const BELOW_THE_LEAD = { rootMargin: '600px 0px' }

// How far down the page readers get, and which block they open stories from.
// Each block carries its key as `data-section`; see useAnalytics.
const root = ref<HTMLElement | null>(null)
useSectionsSeen('front-section-seen', root, page)
</script>

<template>
  <div
    ref="root"
    class="space-y-24 py-12"
    @click="onStoryOpen"
    @auxclick="onStoryOpen"
  >
    <!-- The welcome film, for a reader who arrives with ?video in the link. -->
    <WelcomeFilmModal />
    <UAlert
      v-if="error"
      color="error"
      variant="subtle"
      :title="$t('common.error')"
      :actions="[{ label: $t('common.retry'), onClick: () => refresh() }]"
    />

    <!-- `isPending` means there is no data yet. Normal document loads arrive
         server-rendered and hydrate from the same transport-independent cache
         key; this remains a fallback for client navigation without cached data. -->
    <div
      v-else-if="isPending"
      class="space-y-8"
    >
      <USkeleton class="h-56 w-full" />
      <div class="grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
        <USkeleton
          v-for="n in 4"
          :key="n"
          class="h-28 w-full"
        />
      </div>
    </div>

    <template v-else-if="page">
      <!-- The lead: one story at full size, its picture beside it when the
           publisher nominated one. The headline is the action; there is no
           button, because a button says the reader is not there yet. -->
      <section
        v-if="page.lead"
        data-section="lead"
        class="grid gap-10 border-b border-default pb-14"
        :class="showLeadImage ? 'md:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]' : ''"
      >
        <div
          class="flex flex-col justify-center gap-5"
          :class="showLeadImage ? 'order-2 md:order-1' : ''"
        >
          <p class="flex flex-wrap items-center gap-x-3 gap-y-2">
            <span class="section-tag">{{ $t('home.lead') }}</span>
            <span class="text-note text-muted">{{ $t('story.newsroomCount', { n: talliedNewsrooms(page.lead.outlets) }, talliedNewsrooms(page.lead.outlets)) }}<CommentaryCount :story="page.lead" /></span>
          </p>
          <NuxtLink
            :to="localePath(`/story/${page.lead.slug}`)"
            class="group block"
          >
            <h1
              class="headline text-3xl sm:text-4xl lg:text-[2.6rem] group-hover:underline decoration-1 underline-offset-4"
              :class="isStorySeen(page.lead.slug) ? 'text-muted' : ''"
            >
              {{ page.lead.title }}
            </h1>
          </NuxtLink>
          <p
            v-if="page.lead.summary"
            class="prose-serif max-w-2xl text-lg text-default line-clamp-4"
          >
            {{ page.lead.summary }}
          </p>
          <!-- No article count and no spread beneath the instruments: the
               tally already shows every newsroom, and the number above it
               counts the same dots. -->
          <div class="flex max-w-lg items-center gap-4 pb-3">
            <LeanDots
              class="min-w-0 flex-1"
              :outlets="page.lead.outlets"
              :flags="page.lead.coverage?.flags"
              size="lg"
              labels
            />
            <RegionMap
              :by-language="page.lead.coverage?.by_language"
              :tracked="page.lead.coverage?.newsrooms_tracked"
              :size="72"
            />
          </div>
        </div>

        <PreviewImage
          v-if="showLeadImage"
          :src="page.lead.illustration_url"
          :to="localePath(`/story/${page.lead.slug}`)"
          :alt="page.lead.title"
          rounded="rounded-none"
          class="order-1 min-h-56 md:order-2 md:min-h-0"
          fill
          priority
        />
      </section>

      <!-- Subjects that keep producing stories go under «Breit berichtet»
           (owner, 2026-10-05); here only on a day without that block. -->
      <SubjectBand
        v-if="!sectionRows.some(row => row.key === 'top')"
        :subjects="page.subjects"
      />

      <template
        v-for="row in sectionRows"
        :key="row.key"
      >
        <!-- The two blind spots level with each other, left on the left: side
             by side they are the comparison this product exists to make. -->
        <section
          v-if="row.kind === 'pair'"
          data-section="blind-spots"
          class="section-bar pt-3"
        >
          <header class="flex flex-wrap items-center gap-x-4 gap-y-2 pb-6">
            <h2 class="section-tag">
              {{ $t('home.blindSpots') }}
            </h2>
            <p class="text-note text-muted">
              {{ $t('home.blindSpotsHint') }}
            </p>
          </header>
          <!-- On a phone the two sides stack, each under its own head: two
               139px columns of headlines were unreadable and pushed the page
               into horizontal scroll (mobile pass, 2026-09-07). -->
          <div class="space-y-10 md:hidden">
            <div
              v-for="section in row.sections"
              :key="`stack-${section.key}`"
            >
              <h3 class="border-b border-default pb-2 text-micro font-semibold uppercase tracking-[0.08em] text-muted">
                {{ $t(`home.${sectionKey(section.key)}`) }}<span class="font-normal normal-case tracking-normal"> · {{ $t('home.storyCount', { n: sideCount(row.sections, section) }, sideCount(row.sections, section)) }}</span>
              </h3>
              <p
                v-if="!sideCount(row.sections, section)"
                class="py-6 text-note text-muted"
              >
                {{ $t('home.blindSpotNone') }}
              </p>
              <div class="divide-y divide-default">
                <LazyStoryTile
                  v-for="story in (section.stories ?? []).slice(0, sideCount(row.sections, section))"
                  :key="story.id"
                  :hydrate-on-visible="BELOW_THE_LEAD"
                  :story="story"
                  variant="row"
                  stacked
                  class="py-6"
                />
              </div>
            </div>
          </div>
          <!-- From md up, both sides as ONE grid, like the region block: row
               n left and row n right share a grid row, so every hairline runs
               straight across both columns. Two independent columns could
               never align, because headlines and abstracts wrap differently.
               Both carry the same number of stories (sideCount); no fold --
               nothing on the home page hides behind a click, and what falls
               over the shared count waits for another day's rotation. -->
          <div class="hidden md:grid md:grid-cols-2">
            <h3
              v-for="(section, index) in row.sections"
              :key="`head-${section.key}`"
              class="border-b border-default pb-2 text-micro font-semibold uppercase tracking-[0.08em] text-muted"
              :class="index ? 'border-l pl-12' : 'pr-12'"
            >
              {{ $t(`home.${sectionKey(section.key)}`) }}<span class="font-normal normal-case tracking-normal"> · {{ $t('home.storyCount', { n: sideCount(row.sections, section) }, sideCount(row.sections, section)) }}</span>
            </h3>
            <template
              v-for="cell in pairCells(row.sections)"
              :key="cell.key"
            >
              <div
                class="py-6"
                :class="[
                  cell.column ? 'border-l border-default pl-12' : 'pr-12',
                  cell.last ? 'pb-0' : 'border-b border-default'
                ]"
              >
                <LazyStoryTile
                  v-if="cell.story"
                  :hydrate-on-visible="BELOW_THE_LEAD"
                  :story="cell.story"
                  variant="row"
                  stacked
                  class="flex h-full flex-col justify-center"
                />
                <p
                  v-else-if="cell.empty"
                  class="text-note text-muted"
                >
                  {{ $t('home.blindSpotNone') }}
                </p>
              </div>
            </template>
          </div>
        </section>

        <!-- The language axis, on its own ground: first the stories that
             crossed all three borders, then the three regions as one aligned
             grid -- the border a story did or did not cross, read across. -->
        <div
          v-else-if="row.kind === 'languages'"
          class="-mx-5 space-y-14 bg-paper-2 px-5 py-12 sm:-mx-8 sm:px-8"
        >
          <LazyHomeSection
            v-if="row.trilingual"
            :hydrate-on-visible="BELOW_THE_LEAD"
            :title="$t('home.allThree')"
            :hint="hintFor('all_three_languages')"
            :stories="row.trilingual.stories ?? []"
            layout="trilingual"
            region="all"
            data-section="all_three_languages"
          />
          <section
            v-if="regionRowCount(row.sections) > 0"
            data-section="language-borders"
            class="section-bar pt-3"
          >
            <header class="flex flex-wrap items-center gap-x-4 gap-y-2 pb-6">
              <h2 class="section-tag">
                {{ $t('home.languageBorders') }}
              </h2>
              <p class="text-note text-muted">
                {{ $t('home.languageBordersHint') }}
              </p>
            </header>
            <!-- Phone: one region after another, each under its own head. -->
            <div class="space-y-10 md:hidden">
              <div
                v-for="section in row.sections"
                :key="`stack-${section.key}`"
              >
                <div class="flex items-center gap-2 border-b border-default pb-2">
                  <RegionMap
                    :by-language="{ [REGION_OF[section.key]!]: 1 }"
                    :tracked="{ [REGION_OF[section.key]!]: 1 }"
                    :size="40"
                  />
                  <h3 class="text-micro font-semibold uppercase tracking-[0.08em] text-muted">
                    {{ $t(`home.${sectionKey(section.key)}`) }}
                  </h3>
                </div>
                <div class="divide-y divide-default">
                  <LazyStoryTile
                    v-for="story in (section.stories ?? []).slice(0, regionRowCount(row.sections))"
                    :key="story.id"
                    :hydrate-on-visible="BELOW_THE_LEAD"
                    :story="story"
                    variant="row"
                    stacked
                    no-map
                    :summary-lines="4"
                    class="py-6"
                  />
                </div>
              </div>
            </div>
            <div
              class="hidden gap-x-10 gap-y-0 md:grid"
              :style="{ gridTemplateColumns: `repeat(${row.sections.length}, minmax(0, 1fr))` }"
            >
              <div
                v-for="section in row.sections"
                :key="section.key"
                class="flex items-center gap-2 border-b border-default pb-2"
              >
                <RegionMap
                  :by-language="{ [REGION_OF[section.key]!]: 1 }"
                  :tracked="{ [REGION_OF[section.key]!]: 1 }"
                  :size="40"
                />
                <h3 class="text-micro font-semibold uppercase tracking-[0.08em] text-muted">
                  {{ $t(`home.${sectionKey(section.key)}`) }}
                </h3>
              </div>
              <!-- No per-story map -- the column head already names the
                   region -- and a four-line abstract, so each story earns
                   its height with text rather than repeated iconography. -->
              <div
                v-for="cell in regionCells(row.sections)"
                :key="cell.key"
                class="border-b border-default py-7"
              >
                <LazyStoryTile
                  :hydrate-on-visible="BELOW_THE_LEAD"
                  :story="cell.story"
                  variant="row"
                  stacked
                  no-map
                  :summary-lines="4"
                />
              </div>
            </div>
          </section>
        </div>

        <LazyHomeSection
          v-else
          :hydrate-on-visible="BELOW_THE_LEAD"
          :title="$t(`home.${sectionKey(row.sections[0]!.key)}`)"
          :hint="hintFor(row.sections[0]!.key)"
          :stories="row.sections[0]!.stories ?? []"
          :layout="LAYOUT[row.sections[0]!.key] ?? 'spread'"
          :image="IMAGES[row.sections[0]!.key] ?? false"
          :data-section="row.sections[0]!.key"
        />

        <!-- Subjects that keep producing stories, a dated row each
             (docs/decisions/0032), directly under the broadly covered
             stories. Their stories appear here and in no other row. -->
        <SubjectBand
          v-if="row.key === 'top'"
          :subjects="page.subjects"
        />
      </template>

      <div>
        <!-- What the page is showing, by whose coverage it is. A number a reader
             can check is worth more than a promise on the methodology page. -->
        <footer
          v-if="balanceRows.length"
          data-section="balance"
          class="section-rule flex flex-wrap items-baseline gap-x-6 gap-y-2 pt-4 text-meta"
        >
          <span class="font-semibold">{{ $t('home.balance') }}</span>
          <span
            v-for="row in balanceRows"
            :key="row.key"
            class="text-muted"
          >
            {{ $t(`balance.${row.key}`) }} <span class="font-semibold tabular-nums text-default">{{ row.count }}</span>
          </span>
          <NuxtLink
            :to="localePath('/balance')"
            class="ml-auto text-muted underline decoration-hairline underline-offset-3 hover:text-default"
          >
            {{ $t('nav.balance') }} →
          </NuxtLink>
        </footer>

        <!-- The way past this page: every story that has left it is in the
             archive, filed under the day it began. Quiet, and set under the
             page's closing line rather than as a section of its own. -->
        <p
          data-section="archive"
          class="mt-8 text-note"
        >
          <NuxtLink
            :to="localePath('/archiv')"
            class="text-muted underline decoration-hairline underline-offset-3 hover:text-default"
          >
            {{ $t('archive.older') }} →
          </NuxtLink>
        </p>
      </div>
    </template>
  </div>
</template>
