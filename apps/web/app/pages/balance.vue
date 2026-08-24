<script setup lang="ts">
import { balanceQuery } from '~/client/@pinia/colada.gen'

/**
 * The self-audit.
 *
 * unbubble's entire claim is that coverage has measurable bias, which leaves it
 * no standing to be unmeasured itself. Everything here is a count of what we
 * selected -- never a judgement -- and the political buckets come from the fög
 * study through the same code path as every other lean on the site, so this page
 * cannot flatter the rest of it (CLAUDE.md 1.3).
 */
const { t, locale } = useI18n()
const { data, isLoading } = useQuery(() => balanceQuery({ query: { lang: locale.value } }))

useSeoMeta({ title: () => t('balance.title'), description: () => t('balance.lede') })

const LEAN_TONE: Record<string, string> = {
  left: 'var(--color-lean-left)',
  centre: 'var(--color-lean-centre)',
  right: 'var(--color-lean-right)',
  // Hatched, not a colour of its own, and the same hatch the ownership bar uses
  // for a holding whose size was never published. "Not measured" is an absence
  // in the data, and giving it a solid fill would make it look like a fourth
  // political position (CLAUDE.md 1.3). It was `--color-hairline` first, which
  // is the track colour -- so the longest bar on the page rendered invisible.
  unrated:
    'repeating-linear-gradient(45deg,var(--color-lean-centre),var(--color-lean-centre) 3px,transparent 3px,transparent 7px)'
}
const REGION_TONE = 'var(--color-pine-600)'

const page = computed(() => data.value?.page)
const corpus = computed(() => data.value?.corpus)

/**
 * Whether the page is a *selection* at all yet.
 *
 * With a small corpus every published story fits on the front page, so the two
 * scopes are the same rows and comparing them says nothing. Saying so is the
 * honest move: a dashboard that presents an identity as a finding is worse than
 * one that admits it has nothing to compare yet.
 */
const isSelection = computed(
  () => (page.value?.stories ?? 0) > 0 && (page.value?.stories ?? 0) < (corpus.value?.stories ?? 0)
)

function outletRows(scope: typeof page.value) {
  return (scope?.outlets ?? []).map(o => ({
    key: o.slug,
    label: o.name,
    value: o.articles ?? 0,
    colour: LEAN_TONE[o.lean ?? 'unrated'],
    note: o.language
  }))
}

/**
 * No "unrated" row. Every tracked outlet carries a position -- eight measured by
 * fög, six classified by us -- and a permanently empty fourth bar would read as
 * a category rather than as the zero it is. Enforced by a seed test rather than
 * assumed, so it cannot come back silently.
 */
function leanRows(scope: typeof page.value) {
  const l = scope?.lean
  return [
    { key: 'left', label: t('coverage.left'), value: l?.with_left ?? 0, colour: LEAN_TONE.left },
    { key: 'centre', label: t('coverage.centre'), value: l?.with_centre ?? 0, colour: LEAN_TONE.centre },
    { key: 'right', label: t('coverage.right'), value: l?.with_right ?? 0, colour: LEAN_TONE.right }
  ]
}

/**
 * Named for the side that is *missing*, which is the inverse of the field name
 * and the clearer reading: `right_not_left` is a story with no left voice in it,
 * and "Ohne linke Stimmen" says that directly where "Rechts, nicht links" made
 * the reader work out which half was the subject.
 *
 * Coloured by the absent side too, so the bar and the label agree.
 */
function asymmetryRows(scope: typeof page.value) {
  const l = scope?.lean
  return [
    { key: 'no-left', label: t('balance.noLeft'), value: l?.right_not_left ?? 0, colour: LEAN_TONE.right },
    { key: 'no-right', label: t('balance.noRight'), value: l?.left_not_right ?? 0, colour: LEAN_TONE.left },
    { key: 'both', label: t('balance.bothSides'), value: l?.both_sides ?? 0, colour: 'var(--color-pine-600)' },
    { key: 'neither', label: t('balance.neitherSide'), value: l?.neither_side ?? 0, colour: LEAN_TONE.centre }
  ]
}

const REGIONS = ['de', 'fr', 'it'] as const

function regionRows(scope: typeof page.value, field: 'articles' | 'stories' | 'only') {
  const source = (scope?.regions?.[field] ?? {}) as Record<string, number>
  return REGIONS.map(code => ({
    key: code,
    label: t(`coverage.region_${code}`),
    value: source[code] ?? 0,
    colour: REGION_TONE
  }))
}

/** Articles per newsroom we track there -- the share the raw count hides. */
function perNewsroom(scope: typeof page.value) {
  const articles = (scope?.regions?.articles ?? {}) as Record<string, number>
  const tracked = (scope?.regions?.newsrooms_tracked ?? {}) as Record<string, number>
  return REGIONS.map(code => ({
    key: code,
    label: t(`coverage.region_${code}`),
    value: tracked[code] ? Math.round((articles[code] ?? 0) / tracked[code]) : 0,
    colour: REGION_TONE,
    note: `${articles[code] ?? 0} / ${tracked[code] ?? 0}`
  }))
}
</script>

<template>
  <UContainer class="py-10 space-y-10">
    <header class="space-y-3 max-w-2xl">
      <h1 class="headline text-3xl sm:text-4xl">
        {{ $t('balance.title') }}
      </h1>
      <p class="text-muted leading-relaxed">
        {{ $t('balance.lede') }}
      </p>
      <p class="text-xs text-muted">
        {{ $t('balance.method') }}
      </p>
    </header>

    <div
      v-if="isLoading"
      class="space-y-4"
    >
      <USkeleton
        v-for="n in 5"
        :key="n"
        class="h-32 w-full"
      />
    </div>

    <template v-else-if="page">
      <!-- Headline counts -->
      <section class="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div
          v-for="stat in [
            { k: 'stories', v: page.stories },
            { k: 'articles', v: page.articles },
            { k: 'newsrooms', v: page.newsrooms },
            { k: 'outlets', v: page.outlets?.length ?? 0 }
          ]"
          :key="stat.k"
          class="rounded-xl border border-default bg-elevated/40 p-4"
        >
          <p class="text-2xl font-semibold tabular-nums">
            {{ stat.v }}
          </p>
          <p class="eyebrow text-muted">
            {{ $t(`balance.stat_${stat.k}`) }}
          </p>
        </div>
      </section>

      <!-- Who is doing the classifying. First, because every other political
           number on this page depends on the answer: once the six titles fög
           never measured carry our own side, "unrated" reads zero and a reader
           would otherwise take the whole political picture for measurement. -->
      <section class="space-y-3">
        <div class="space-y-1">
          <h2 class="text-lg font-semibold">
            {{ $t('balance.provenanceTitle') }}
          </h2>
          <p class="text-sm text-muted max-w-2xl">
            {{ $t('balance.provenanceHint') }}
          </p>
        </div>
        <BalanceBars
          :rows="[
            { key: 'measured', label: $t('balance.measuredArticles'), value: page.measured_articles ?? 0, colour: 'var(--color-pine-600)' },
            { key: 'editorial', label: $t('balance.editorialArticles'), value: page.editorial_articles ?? 0, colour: 'repeating-linear-gradient(45deg,var(--color-pine-600),var(--color-pine-600) 3px,transparent 3px,transparent 7px)' }
          ]"
          :total="page.articles"
          share
        />
      </section>

      <!-- The asymmetry: the number this page exists for -->
      <section class="space-y-3">
        <div class="space-y-1">
          <h2 class="text-lg font-semibold">
            {{ $t('balance.asymmetryTitle') }}
          </h2>
          <p class="text-sm text-muted max-w-2xl">
            {{ $t('balance.asymmetryHint') }}
          </p>
        </div>
        <BalanceBars
          :rows="asymmetryRows(page)"
          :total="page.stories"
          share
        />
      </section>

      <!-- Which positions are present at all -->
      <section class="space-y-3">
        <div class="space-y-1">
          <h2 class="text-lg font-semibold">
            {{ $t('balance.presenceTitle') }}
          </h2>
          <p class="text-sm text-muted max-w-2xl">
            {{ $t('balance.presenceHint') }}
          </p>
        </div>
        <BalanceBars
          :rows="leanRows(page)"
          :total="page.stories"
          share
        />
      </section>

      <!-- Language regions -->
      <section class="grid gap-8 lg:grid-cols-2">
        <div class="space-y-3">
          <div class="space-y-1">
            <h2 class="text-lg font-semibold">
              {{ $t('balance.regionTitle') }}
            </h2>
            <p class="text-sm text-muted">
              {{ $t('balance.regionHint') }}
            </p>
          </div>
          <BalanceBars
            :rows="regionRows(page, 'articles')"
            :total="page.articles"
            share
          />
          <p class="eyebrow text-muted pt-2">
            {{ $t('balance.perNewsroom') }}
          </p>
          <BalanceBars :rows="perNewsroom(page)" />
        </div>

        <div class="space-y-3">
          <div class="space-y-1">
            <h2 class="text-lg font-semibold">
              {{ $t('balance.onlyRegionTitle') }}
            </h2>
            <p class="text-sm text-muted">
              {{ $t('balance.onlyRegionHint') }}
            </p>
          </div>
          <BalanceBars
            :rows="regionRows(page, 'only')"
            :total="page.stories"
            share
          />
        </div>
      </section>

      <!-- Per outlet -->
      <section class="space-y-3">
        <div class="space-y-1">
          <h2 class="text-lg font-semibold">
            {{ $t('balance.outletTitle') }}
          </h2>
          <p class="text-sm text-muted max-w-2xl">
            {{ $t('balance.outletHint') }}
          </p>
        </div>
        <BalanceBars
          :rows="outletRows(page)"
          :total="page.articles"
          share
        />
      </section>

      <!-- Page against corpus -->
      <section class="space-y-3">
        <div class="space-y-1">
          <h2 class="text-lg font-semibold">
            {{ $t('balance.vsCorpusTitle') }}
          </h2>
          <p class="text-sm text-muted max-w-2xl">
            {{ isSelection ? $t('balance.vsCorpusHint') : $t('balance.vsCorpusIdentical') }}
          </p>
        </div>
        <div
          v-if="isSelection && corpus"
          class="grid gap-6 sm:grid-cols-2"
        >
          <div class="space-y-2">
            <p class="eyebrow text-muted">
              {{ $t('balance.scopePage') }}
            </p>
            <BalanceBars
              :rows="asymmetryRows(page)"
              :total="page.stories"
              share
            />
          </div>
          <div class="space-y-2">
            <p class="eyebrow text-muted">
              {{ $t('balance.scopeCorpus') }}
            </p>
            <BalanceBars
              :rows="asymmetryRows(corpus)"
              :total="corpus.stories"
              share
            />
          </div>
        </div>
      </section>
    </template>
  </UContainer>
</template>
