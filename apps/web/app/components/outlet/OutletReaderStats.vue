<script setup lang="ts">
import { LANGUAGES } from '#shared/domain/locales'
import { getOutletStatisticsQuery } from '~/client/@pinia/colada.gen'

/**
 * How many readers unbubble sent this newsroom, and from where.
 *
 * The figure a newsroom most wants from an aggregator, and the one that makes
 * the aggregator's case: we send readers to your articles, we do not keep
 * them (docs/product.md 1.3). Readers see it too; it is the same transparency
 * as the ownership chart above it.
 *
 * Renders nothing until the pipeline has collected a first period, so an
 * outlet page never shows an empty statistics block.
 */
const props = defineProps<{ slug: string, name: string }>()

const { t, locale } = useI18n()
const localePath = useLocalePath()
const { data } = useQuery(() =>
  transportIndependentQuery(getOutletStatisticsQuery({ path: { slug: props.slug } }))
)
const current = computed(() => data.value?.current ?? null)
const withheld = computed(() => t('stats.withheld', { min: data.value?.min_count ?? 10 }))
const periodLine = useStatsPeriod()

function count(value: number | null | undefined): string {
  if (value === null || value === undefined) return withheld.value
  return value.toLocaleString(`${locale.value}-CH`)
}

const TONE = 'var(--color-ink-700)'
// Names in «Was auffällt» jump within the page (docs/decisions/0030) and
// send no `insight` click; periods counted before 2026-10-03 still carry some.
const PLACEMENTS = ['lead', 'more', 'insight', 'copy', 'rerun', 'photo-credit'] as const

const fromRows = computed(() =>
  LANGUAGES.map(code => ({
    key: code,
    label: t(`stats.lang.${code}`),
    value: current.value?.clicks_by_site_lang[code] ?? null,
    colour: TONE
  }))
)
const placementRows = computed(() =>
  PLACEMENTS
    .filter(key => key in (current.value?.clicks_by_placement ?? {}))
    .map(key => ({
      key,
      label: t(`stats.placement.${key}`),
      value: current.value?.clicks_by_placement[key] ?? null,
      colour: TONE
    }))
)
</script>

<template>
  <section
    v-if="current"
    class="section-rule mt-12 space-y-6 pt-5"
  >
    <div class="max-w-2xl space-y-2">
      <p class="eyebrow">
        {{ $t('stats.outletTitle') }}
      </p>
      <p class="text-sm leading-relaxed text-muted">
        {{ $t('stats.outletLede', { name }) }}
        {{ periodLine(current.period) }}
      </p>
    </div>

    <p
      v-if="current.clicks === 0"
      class="text-sm text-muted"
    >
      {{ $t('stats.outletEmpty', { name }) }}
    </p>

    <template v-else>
      <div class="grid grid-cols-2 gap-3 sm:max-w-md">
        <PaperNumber
          :value="count(current.clicks)"
          :label="$t('stats.outletClicks')"
        />
        <PaperNumber
          :value="count(current.readers)"
          :label="$t('stats.outletReaders')"
        />
      </div>
      <div class="grid gap-5 xl:grid-cols-2">
        <BalanceFigure
          :title="$t('stats.fromTitle')"
          :hint="$t('stats.fromHint')"
          :unit="$t('stats.unitArticles')"
        >
          <BalanceBars
            :rows="fromRows"
            :withheld="withheld"
          />
        </BalanceFigure>
        <BalanceFigure
          v-if="placementRows.length"
          :title="$t('stats.placementTitle')"
          :hint="$t('stats.placementHint')"
          :unit="$t('stats.unitArticles')"
        >
          <BalanceBars
            :rows="placementRows"
            :withheld="withheld"
          />
        </BalanceFigure>
      </div>
    </template>

    <NuxtLink
      :to="localePath('/statistik')"
      class="inline-block text-xs text-muted underline decoration-hairline underline-offset-2 hover:text-default"
    >{{ $t('stats.allStats') }} →</NuxtLink>
  </section>
</template>
