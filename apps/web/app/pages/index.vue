<script setup lang="ts">
import { homeQuery } from '~/client/@pinia/colada.gen'

/**
 * The front page. Structured like a newspaper, but ranked by *coverage* rather
 * than by editorial judgement — every section answers a factual question the
 * data can settle.
 *
 * Five blocks, along the two axes of the product (design study 2026-08-28):
 * the broadly covered stories; the political blind spots; the language
 * borders; the stories only one newsroom carried; and the latest. Which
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
const { data, isLoading, error, refresh } = useQuery(
  () => homeQuery({ query: { lang: locale.value } })
)

useSeoMeta({
  title: () => t('feed.title'),
  description: () => t('site.description')
})

/** A hero image is shown when the publisher nominated one; the panel is one
 * column when they did not, rather than half of it showing a placeholder. */
const showLeadImage = computed(() => Boolean(data.value?.lead?.preview_image_url))

/**
 * API section keys are snake_case; i18n keys are camelCase and predate them.
 * Mapped rather than renamed on either side: the API key is a stable contract
 * and the i18n keys are already translated in three files.
 */
const I18N_KEY: Record<string, string> = {
  for_the_left: 'forTheLeft',
  for_the_right: 'forTheRight',
  most_contested: 'mostContested',
  all_three_languages: 'allThree',
  public_only: 'publicOnly',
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
 * (carousel / list) is the fallback for anything not named here.
 */
const LAYOUT: Record<string, 'feature' | 'spread' | 'trilingual' | 'voices' | 'classic' | 'ledger' | 'carousel' | 'rhythm'> = {
  top: 'feature',
  most_contested: 'spread',
  all_three_languages: 'trilingual',
  unique_perspective: 'voices',
  // A steady 2-1-2-1 cadence: the classic one-line list read as an
  // afterthought, and the picture-led feature split looked wrong without
  // pictures -- which stay reserved for the lead and the broad block
  // (decision 2026-08-28). Order stays purely chronological.
  latest: 'rhythm',
  public_only: 'ledger'
}

/** Publisher images only on the broad block. */
const IMAGES: Record<string, boolean> = { top: true }

const REGION_OF: Record<string, 'de' | 'fr' | 'it'> = { region_de: 'de', region_fr: 'fr', region_it: 'it' }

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
  'most_contested',
  'languages',
  'public_only',
  'latest'
] as const

const PAIRED = ['for_the_left', 'for_the_right'] as const
const REGIONS = ['region_de', 'region_fr', 'region_it'] as const

type Section = NonNullable<NonNullable<typeof data.value>['sections']>[number]
interface Row { key: string, kind: 'single' | 'pair' | 'languages', sections: Section[], trilingual?: Section }

const sectionRows = computed<Row[]>(() => {
  const sections = data.value?.sections ?? []
  const byKey = new Map(sections.map(s => [s.key, s]))
  const rows: Row[] = []
  for (const key of ORDER) {
    if (key === 'blind-spots') {
      const both = PAIRED.map(k => byKey.get(k)).filter((s): s is Section => Boolean(s))
      // One blind-spot column alone is not a comparison; it renders full width.
      if (both.length) rows.push({ key, kind: both.length === 2 ? 'pair' : 'single', sections: both })
    } else if (key === 'languages') {
      // The language axis as one block: the stories that crossed all three
      // borders, then the three regions side by side, on one tinted ground.
      const regions = REGIONS.map(k => byKey.get(k)).filter((s): s is Section => Boolean(s))
      const trilingual = byKey.get('all_three_languages')
      if (regions.length || trilingual) rows.push({ key, kind: 'languages', sections: regions, trilingual })
    } else {
      const section = byKey.get(key)
      if (section) rows.push({ key, kind: 'single', sections: [section] })
    }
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
  const cells: { key: string, section: Section, story: NonNullable<Section['stories']>[number] }[] = []
  for (let row = 0; row < regionRowCount(sections); row++) {
    for (const section of sections) {
      cells.push({ key: `${section.key}-${row}`, section, story: section.stories![row]! })
    }
  }
  return cells
}

/**
 * The blind-spot pair shows the same number of stories on both sides -- the
 * smaller side's count, at least one. Two columns of different length read
 * as one side missing a story, and with the fold gone (nothing on the home
 * page hides behind a click) equal counts are what keeps the pair level.
 * What falls over the shared count waits for another day's rotation.
 */
function pairCount(sections: Section[]): number {
  return Math.max(1, Math.min(...sections.map(s => s.stories?.length ?? 0)))
}

/** The pair's cells, row-major, so both columns share every grid row. */
function pairCells(sections: Section[]) {
  const rows = pairCount(sections)
  const cells: {
    key: string
    story: NonNullable<Section['stories']>[number]
    column: number
    last: boolean
  }[] = []
  for (let row = 0; row < rows; row++) {
    for (const [column, section] of sections.entries()) {
      const story = section.stories?.[row]
      if (story) cells.push({ key: `${section.key}-${row}`, story, column, last: row === rows - 1 })
    }
  }
  return cells
}

/** Classes with something in them, in a fixed order so the row is stable. */
const BALANCE_ORDER = ['all_sides', 'left_lean', 'right_lean', 'left_only', 'right_only', 'centre_only', 'unrated'] as const

const balanceRows = computed(() =>
  BALANCE_ORDER
    .map(key => ({ key, count: data.value?.balance?.[key] ?? 0 }))
    .filter(row => row.count > 0)
)
</script>

<template>
  <div class="space-y-24 py-12">
    <UAlert
      v-if="error"
      color="error"
      variant="subtle"
      :title="$t('common.error')"
      :actions="[{ label: $t('common.retry'), onClick: () => refresh() }]"
    />

    <div
      v-else-if="isLoading"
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

    <template v-else-if="data">
      <!-- The lead: one story at full size, its picture beside it when the
           publisher nominated one. The headline is the action; there is no
           button, because a button says the reader is not there yet. -->
      <section
        v-if="data.lead"
        class="grid gap-10 border-b border-default pb-14"
        :class="showLeadImage ? 'md:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]' : ''"
      >
        <div
          class="flex flex-col justify-center gap-5"
          :class="showLeadImage ? 'order-2 md:order-1' : ''"
        >
          <p class="flex flex-wrap items-center gap-x-3 gap-y-2">
            <span class="section-tag">{{ $t('home.lead') }}</span>
            <span class="text-[13.5px] text-muted">{{ $t('story.newsroomCount', { n: data.lead.newsroom_count }, data.lead.newsroom_count) }}</span>
          </p>
          <NuxtLink
            :to="localePath(`/story/${data.lead.slug}`)"
            class="group block"
          >
            <h1
              class="headline text-3xl sm:text-4xl lg:text-[2.6rem] group-hover:underline decoration-1 underline-offset-4"
              :class="isStorySeen(data.lead.slug) ? 'text-muted' : ''"
            >
              {{ data.lead.title }}
            </h1>
          </NuxtLink>
          <p
            v-if="data.lead.summary"
            class="prose-serif max-w-2xl text-lg text-default line-clamp-4"
          >
            {{ data.lead.summary }}
          </p>
          <div class="flex max-w-lg items-center gap-4 pb-3">
            <LeanDots
              class="min-w-0 flex-1"
              :outlets="data.lead.outlets"
              :flags="data.lead.coverage?.flags"
              size="lg"
              labels
            />
            <RegionMap
              :by-language="data.lead.coverage?.by_language"
              :tracked="data.lead.coverage?.newsrooms_tracked"
              :size="72"
            />
          </div>
          <p class="text-xs text-muted">
            {{ $t('story.articleCount', { n: data.lead.article_count }, data.lead.article_count) }}
            <template v-if="data.lead.coverage?.lean_spread != null">
              · {{ $t('story.spreadShort', { n: Math.round(data.lead.coverage.lean_spread) }) }}
            </template>
          </p>
        </div>

        <NuxtLink
          v-if="showLeadImage"
          :to="localePath(`/story/${data.lead.slug}`)"
          class="order-1 min-h-56 md:order-2 md:min-h-0"
        >
          <PreviewImage
            :src="data.lead.preview_image_url"
            :alt="data.lead.title"
            rounded="rounded-none"
            class="duotone h-full !aspect-auto"
            priority
          />
        </NuxtLink>
      </section>

      <template
        v-for="row in sectionRows"
        :key="row.key"
      >
        <!-- The two blind spots level with each other, left on the left: side
             by side they are the comparison this product exists to make. -->
        <section
          v-if="row.kind === 'pair'"
          class="section-bar pt-3"
        >
          <header class="flex flex-wrap items-center gap-x-4 gap-y-2 pb-6">
            <h2 class="section-tag">
              {{ $t('home.blindSpots') }}
            </h2>
            <p class="text-[13.5px] text-muted">
              {{ $t('home.blindSpotsHint') }}
            </p>
          </header>
          <!-- Both sides as ONE grid, like the region block: row n left and
               row n right share a grid row, so every hairline runs straight
               across both columns. Two independent columns could never
               align, because headlines and abstracts wrap differently. Both
               carry the same number of stories (pairCount); no fold --
               nothing on the home page hides behind a click, and what falls
               over the shared count waits for another day's rotation. -->
          <div
            class="grid"
            style="grid-template-columns: repeat(2, minmax(0, 1fr))"
          >
            <h3
              v-for="(section, index) in row.sections"
              :key="`head-${section.key}`"
              class="border-b border-default pb-2 text-[11px] font-semibold uppercase tracking-[0.08em] text-muted"
              :class="index ? 'border-l pl-12' : 'pr-12'"
            >
              {{ $t(`home.${sectionKey(section.key)}`) }}<span class="font-normal normal-case tracking-normal"> · {{ $t('home.storyCount', { n: pairCount(row.sections) }, pairCount(row.sections)) }}</span>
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
                <StoryTile
                  :story="cell.story"
                  variant="row"
                  stacked
                  class="flex h-full flex-col justify-center"
                />
              </div>
            </template>
          </div>
        </section>

        <!-- The language axis, on its own ground: first the stories that
             crossed all three borders, then the three regions as one aligned
             grid -- the border a story did or did not cross, read across. -->
        <div
          v-else-if="row.kind === 'languages'"
          class="-mx-5 space-y-14 bg-[var(--color-paper-2)] px-5 py-12 sm:-mx-8 sm:px-8"
        >
          <HomeSection
            v-if="row.trilingual"
            :title="$t('home.allThree')"
            :hint="hintFor('all_three_languages')"
            :stories="row.trilingual.stories ?? []"
            layout="trilingual"
            region="all"
          />
          <section
            v-if="regionRowCount(row.sections) > 0"
            class="section-bar pt-3"
          >
            <header class="flex flex-wrap items-center gap-x-4 gap-y-2 pb-6">
              <h2 class="section-tag">
                {{ $t('home.languageBorders') }}
              </h2>
              <p class="text-[13.5px] text-muted">
                {{ $t('home.languageBordersHint') }}
              </p>
            </header>
            <div
              class="grid gap-x-10 gap-y-0"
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
                <h3 class="text-[11px] font-semibold uppercase tracking-[0.08em] text-muted">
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
                <StoryTile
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

        <HomeSection
          v-else
          :title="$t(`home.${sectionKey(row.sections[0]!.key)}`)"
          :hint="hintFor(row.sections[0]!.key)"
          :stories="row.sections[0]!.stories ?? []"
          :layout="LAYOUT[row.sections[0]!.key] ?? 'carousel'"
          :image="IMAGES[row.sections[0]!.key] ?? false"
        />
      </template>

      <!-- What the page is showing, by whose coverage it is. A number a reader
           can check is worth more than a promise on the methodology page. -->
      <footer
        v-if="balanceRows.length"
        class="section-rule flex flex-wrap items-baseline gap-x-6 gap-y-2 pt-4 text-[13px]"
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
          class="ml-auto text-muted underline decoration-[var(--color-hairline)] underline-offset-3 hover:text-default"
        >
          {{ $t('nav.balance') }} →
        </NuxtLink>
      </footer>
    </template>
  </div>
</template>
