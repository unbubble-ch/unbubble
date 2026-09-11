<script setup lang="ts">
import { LANGUAGES } from '#shared/domain/locales'
import { getBalanceReportQuery } from '~/client/@pinia/colada.gen'

/** The front page's self-audit, arranged around the four bias mechanisms from
 * the methodology rather than around the database entities being counted. */
const { t, locale } = useI18n()
const { data, isPending } = useQuery(() =>
  transportIndependentQuery(getBalanceReportQuery({ query: { lang: locale.value } }))
)
const page = computed(() => data.value?.page)

useSeoMeta({ title: () => t('balance.title'), description: () => t('balance.lede') })

const LEAN_TONE: Record<string, string> = {
  left: 'var(--color-ink-950)',
  centre: 'var(--color-ink-400)',
  right: 'var(--color-ink-700)',
  unrated:
    'repeating-linear-gradient(45deg,var(--color-ink-400),var(--color-ink-400) 3px,transparent 3px,transparent 7px)'
}
const REGION_TONE = 'var(--color-ink-700)'
const HATCH
  = 'repeating-linear-gradient(45deg,var(--color-ink-700),var(--color-ink-700) 3px,transparent 3px,transparent 7px)'

const tocItems = computed(() =>
  (['agenda', 'omissions', 'language', 'absence'] as const).map((id, index) => {
    const title = t(`balance.${id}Title`)
    return { id, label: `${index + 1}. ${title}` }
  })
)

function outletRows(scope: typeof page.value) {
  return (scope?.outlets ?? []).map(outlet => ({
    key: outlet.slug,
    label: outlet.name,
    value: outlet.articles ?? 0,
    colour: LEAN_TONE[outlet.lean ?? 'unrated'],
    note: outlet.language.toUpperCase()
  }))
}

function leanRows(scope: typeof page.value) {
  const lean = scope?.lean
  return [
    { key: 'left', label: t('coverage.left'), value: lean?.with_left ?? 0, colour: LEAN_TONE.left },
    { key: 'centre', label: t('coverage.centre'), value: lean?.with_centre ?? 0, colour: LEAN_TONE.centre },
    { key: 'right', label: t('coverage.right'), value: lean?.with_right ?? 0, colour: LEAN_TONE.right }
  ]
}

function asymmetryRows(scope: typeof page.value) {
  const lean = scope?.lean
  return [
    { key: 'no-left', label: t('balance.noLeft'), value: lean?.right_not_left ?? 0, colour: LEAN_TONE.right },
    { key: 'no-right', label: t('balance.noRight'), value: lean?.left_not_right ?? 0, colour: LEAN_TONE.left },
    { key: 'both', label: t('balance.bothSides'), value: lean?.both_sides ?? 0, colour: 'var(--color-ink-700)' },
    { key: 'neither', label: t('balance.neitherSide'), value: lean?.neither_side ?? 0, colour: LEAN_TONE.centre }
  ]
}

function regionRows(scope: typeof page.value, field: 'articles' | 'only') {
  const source = (scope?.regions?.[field] ?? {}) as Record<string, number>
  return LANGUAGES.map(code => ({
    key: code,
    label: t(`coverage.region_${code}`),
    value: source[code] ?? 0,
    colour: REGION_TONE
  }))
}

function perNewsroom(scope: typeof page.value) {
  const articles = (scope?.regions?.articles ?? {}) as Record<string, number>
  const tracked = (scope?.regions?.newsrooms_tracked ?? {}) as Record<string, number>
  return LANGUAGES.map(code => ({
    key: code,
    label: t(`coverage.region_${code}`),
    value: tracked[code] ? Math.round((articles[code] ?? 0) / tracked[code]) : 0,
    colour: REGION_TONE,
    note: `${articles[code] ?? 0} / ${tracked[code] ?? 0}`
  }))
}

function omissionInputRows(scope: typeof page.value) {
  const analysis = scope?.analysis
  return [
    { key: 'retrieved', label: t('balance.retrievedText'), value: analysis?.retrieved_text_articles ?? 0, colour: LEAN_TONE.left },
    { key: 'limited', label: t('balance.limitedInput'), value: analysis?.limited_input_articles ?? 0, colour: LEAN_TONE.centre },
    { key: 'none', label: t('balance.notAnalysed'), value: analysis?.unanalysed_articles ?? 0, colour: HATCH }
  ]
}

function framingRows(scope: typeof page.value) {
  const analysis = scope?.analysis
  return [
    { key: 'evidence', label: t('balance.framingEvidence'), value: analysis?.framing_evidence_articles ?? 0, colour: LEAN_TONE.left },
    { key: 'basic', label: t('balance.basicFraming'), value: analysis?.basic_framing_articles ?? 0, colour: LEAN_TONE.centre },
    { key: 'none', label: t('balance.notAnalysed'), value: analysis?.unanalysed_articles ?? 0, colour: HATCH }
  ]
}

function perspectiveRows(scope: typeof page.value) {
  return [
    { key: 'unique', label: t('balance.uniqueStories'), value: scope?.unique_perspective_stories ?? 0, colour: LEAN_TONE.left },
    { key: 'multiple', label: t('balance.multipleStories'), value: scope?.multiple_perspective_stories ?? 0, colour: LEAN_TONE.centre }
  ]
}
</script>

<template>
  <UContainer class="py-10">
    <div class="grid gap-10 lg:grid-cols-[14rem_1fr]">
      <PaperTOC
        class="hidden lg:block"
        :heading="$t('balance.tocTitle')"
        :items="tocItems"
      />

      <div class="min-w-0 space-y-14">
        <header class="max-w-2xl space-y-3">
          <p class="eyebrow">
            {{ $t('balance.eyebrow') }}
          </p>
          <h1 class="headline text-3xl sm:text-4xl">
            {{ $t('balance.title') }}
          </h1>
          <p class="prose-serif text-lg leading-relaxed text-muted">
            {{ $t('balance.lede') }}
          </p>
          <p class="text-sm leading-relaxed text-muted">
            {{ $t('balance.method') }}
          </p>
        </header>

        <div
          v-if="isPending"
          class="space-y-4"
        >
          <USkeleton
            v-for="n in 5"
            :key="n"
            class="h-32 w-full"
          />
        </div>

        <template v-else-if="page">
          <section class="space-y-4">
            <div class="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <PaperNumber
                :value="page.stories ?? 0"
                :label="$t('balance.stat_stories')"
              />
              <PaperNumber
                :value="page.articles ?? 0"
                :label="$t('balance.stat_articles')"
              />
              <PaperNumber
                :value="page.newsrooms ?? 0"
                :label="$t('balance.stat_newsrooms')"
              />
              <PaperNumber
                :value="page.outlets?.length ?? 0"
                :label="$t('balance.stat_outlets')"
              />
            </div>
            <p class="text-sm leading-relaxed text-muted">
              {{ $t('balance.countNote') }}
            </p>
          </section>

          <section
            id="agenda"
            class="section-bar space-y-6 pt-3 scroll-mt-24"
          >
            <p class="eyebrow text-muted">
              01 · {{ $t('balance.biasType') }}
            </p>
            <h2 class="section-tag">
              {{ $t('balance.agendaTitle') }}
            </h2>
            <p class="max-w-2xl leading-relaxed">
              {{ $t('balance.agendaIntro') }}
            </p>
            <div class="grid gap-5 xl:grid-cols-2">
              <BalanceFigure
                :title="$t('balance.presenceTitle')"
                :hint="$t('balance.presenceHint')"
                :unit="$t('balance.unitStories')"
              >
                <BalanceBars
                  :rows="leanRows(page)"
                  :total="page.stories"
                  share
                />
              </BalanceFigure>
              <BalanceFigure
                :title="$t('balance.regionTitle')"
                :hint="$t('balance.regionHint')"
                :unit="$t('balance.unitArticles')"
              >
                <BalanceBars
                  :rows="regionRows(page, 'articles')"
                  :total="page.articles"
                  share
                />
                <p class="eyebrow pt-5 text-muted">
                  {{ $t('balance.perNewsroom') }}
                </p>
                <BalanceBars
                  class="pt-2"
                  :rows="perNewsroom(page)"
                />
              </BalanceFigure>
            </div>
            <BalanceFigure
              :title="$t('balance.outletTitle')"
              :hint="$t('balance.outletHint')"
              :unit="$t('balance.unitArticles')"
            >
              <BalanceBars
                :rows="outletRows(page)"
                :total="page.articles"
                share
              />
            </BalanceFigure>
          </section>

          <section
            id="omissions"
            class="section-bar space-y-6 pt-3 scroll-mt-24"
          >
            <p class="eyebrow text-muted">
              02 · {{ $t('balance.biasType') }}
            </p>
            <h2 class="section-tag">
              {{ $t('balance.omissionsTitle') }}
            </h2>
            <p class="max-w-2xl leading-relaxed">
              {{ $t('balance.omissionsIntro') }}
            </p>
            <BalanceFigure
              :title="$t('balance.omissionBasisTitle')"
              :hint="$t('balance.omissionBasisHint')"
              :unit="$t('balance.unitArticles')"
            >
              <BalanceBars
                :rows="omissionInputRows(page)"
                :total="page.articles"
                share
              />
            </BalanceFigure>
            <p class="text-sm leading-relaxed text-muted">
              {{ $t('balance.noOmissionScore') }}
            </p>
          </section>

          <section
            id="language"
            class="section-bar space-y-6 pt-3 scroll-mt-24"
          >
            <p class="eyebrow text-muted">
              03 · {{ $t('balance.biasType') }}
            </p>
            <h2 class="section-tag">
              {{ $t('balance.languageTitle') }}
            </h2>
            <p class="max-w-2xl leading-relaxed">
              {{ $t('balance.languageIntro') }}
            </p>
            <BalanceFigure
              :title="$t('balance.framingTitle')"
              :hint="$t('balance.framingHint')"
              :unit="$t('balance.unitArticles')"
            >
              <BalanceBars
                :rows="framingRows(page)"
                :total="page.articles"
                share
              />
            </BalanceFigure>
            <p class="text-sm leading-relaxed text-muted">
              {{ $t('balance.noFramingScore') }}
            </p>
          </section>

          <section
            id="absence"
            class="section-bar space-y-6 pt-3 scroll-mt-24"
          >
            <p class="eyebrow text-muted">
              04 · {{ $t('balance.biasType') }}
            </p>
            <h2 class="section-tag">
              {{ $t('balance.absenceTitle') }}
            </h2>
            <p class="max-w-2xl leading-relaxed">
              {{ $t('balance.absenceIntro') }}
            </p>
            <div class="grid gap-5 xl:grid-cols-2">
              <BalanceFigure
                :title="$t('balance.asymmetryTitle')"
                :hint="$t('balance.asymmetryHint')"
                :unit="$t('balance.unitStories')"
              >
                <BalanceBars
                  :rows="asymmetryRows(page)"
                  :total="page.stories"
                  share
                />
              </BalanceFigure>
              <BalanceFigure
                :title="$t('balance.onlyRegionTitle')"
                :hint="$t('balance.onlyRegionHint')"
                :unit="$t('balance.unitStories')"
              >
                <BalanceBars
                  :rows="regionRows(page, 'only')"
                  :total="page.stories"
                  share
                />
              </BalanceFigure>
            </div>
            <BalanceFigure
              :title="$t('balance.perspectiveTitle')"
              :hint="$t('balance.perspectiveHint')"
              :unit="$t('balance.unitStories')"
            >
              <BalanceBars
                :rows="perspectiveRows(page)"
                :total="page.stories"
                share
              />
            </BalanceFigure>
          </section>

          <section class="section-bar space-y-5 pt-3">
            <h2 class="section-tag">
              {{ $t('balance.provenanceTitle') }}
            </h2>
            <p class="max-w-2xl text-sm leading-relaxed text-muted">
              {{ $t('balance.provenanceHint') }}
            </p>
            <BalanceFigure
              :title="$t('balance.provenanceFigureTitle')"
              :hint="$t('balance.provenanceFigureHint')"
              :unit="$t('balance.unitArticles')"
            >
              <BalanceBars
                :rows="[
                  { key: 'measured', label: $t('balance.measuredArticles'), value: page.measured_articles ?? 0, colour: 'var(--color-ink-700)' },
                  { key: 'editorial', label: $t('balance.editorialArticles'), value: page.editorial_articles ?? 0, colour: HATCH }
                ]"
                :total="page.articles"
                share
              />
            </BalanceFigure>
          </section>
        </template>
      </div>
    </div>
  </UContainer>
</template>
