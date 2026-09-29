<script setup lang="ts">
import { LANGUAGES, swissDateFormat } from '#shared/domain/locales'
import { getStatisticsQuery } from '~/client/@pinia/colada.gen'
import type { SiteStats } from '~/client'

/**
 * Whether unbubble does what it says: send readers to the newsrooms' own
 * articles (docs/product.md 1.3), and across the borders of language and
 * position it exists to cross. The figures are the pipeline's daily copy of
 * the anonymous Umami counts, with the small ones withheld (decision 0020).
 *
 * Ordered as an answer rather than as a dashboard: the one sentence first,
 * then the path from front page to article that explains it, then the
 * details, and how it is counted last. Every label says whether it means a
 * story on unbubble or an article at a newsroom, because a reader does not
 * know that the site uses those two words for two different things.
 */
const { t, locale } = useI18n()
const localePath = useLocalePath()
const runtimeConfig = useRuntimeConfig()
const dashboard = computed(() => String(runtimeConfig.public.analyticsShareUrl || ''))

const { data, isPending } = useQuery(() => transportIndependentQuery(getStatisticsQuery()))
const current = computed(() => data.value?.current ?? null)
const minCount = computed(() => data.value?.min_count ?? 10)
const withheld = computed(() => t('stats.withheld', { min: minCount.value }))

useSeoMeta({ title: () => t('stats.title'), description: () => t('stats.lede') })

const periodLine = useStatsPeriod()
const monthFormat = computed(() => swissDateFormat(locale.value, { month: 'long', year: 'numeric' }))
const monthName = (iso: string) => monthFormat.value.format(new Date(`${iso}T12:00:00`))

/** A count as printed: withheld ones as "< 10", the rest in Swiss digits. */
function count(value: number | null | undefined): string {
  if (value === null || value === undefined) return withheld.value
  return value.toLocaleString(`${locale.value}-CH`)
}

/** A sentence with numbers in it is only written when none of them is withheld. */
const known = (...values: (number | null | undefined)[]) => values.every(v => v !== null && v !== undefined)

const TONE = 'var(--color-ink-700)'
const ZONE_TONE: Record<string, string> = {
  left: 'var(--color-ink-950)',
  centre: 'var(--color-ink-400)',
  right: 'var(--color-ink-700)',
  unmeasured:
    'repeating-linear-gradient(45deg,var(--color-ink-400),var(--color-ink-400) 3px,transparent 3px,transparent 7px)'
}

function funnelRows(stats: SiteStats) {
  return stats.funnel.map(step => ({
    key: step.step,
    label: t(`stats.funnel.${step.step}`),
    value: step.visitors ?? null,
    colour: TONE
  }))
}

const funnelTotal = (stats: SiteStats) => stats.funnel[0]?.visitors ?? undefined

function outletRows(stats: SiteStats) {
  return stats.outlets.map(row => ({
    key: row.outlet.slug,
    label: row.outlet.name,
    value: row.clicks ?? null,
    colour: TONE,
    note: row.readers != null ? t('stats.readers', { n: count(row.readers) }) : undefined,
    to: localePath(`/outlet/${row.outlet.slug}`)
  }))
}

function zoneRows(stats: SiteStats) {
  return (['left', 'centre', 'right', 'unmeasured'] as const).map(zone => ({
    key: zone,
    label: zone === 'unmeasured' ? t('spectrum.unmeasured') : t(`coverage.${zone}`),
    value: stats.clicks_by_zone[zone] ?? null,
    colour: ZONE_TONE[zone]
  }))
}

function languageRows(stats: SiteStats) {
  return LANGUAGES.map(code => ({
    key: code,
    label: t(`stats.lang.${code}`),
    value: stats.visitors_by_language[code] ?? null,
    colour: TONE
  }))
}
</script>

<template>
  <UContainer class="py-10">
    <div class="max-w-4xl space-y-14">
      <header class="max-w-2xl space-y-3">
        <p class="eyebrow">
          {{ $t('stats.eyebrow') }}
        </p>
        <h1 class="headline text-3xl sm:text-4xl">
          {{ $t('stats.title') }}
        </h1>
        <p class="prose-serif text-lg leading-relaxed text-muted">
          {{ $t('stats.lede') }}
        </p>
        <p
          v-if="current"
          class="text-sm text-muted"
        >
          {{ periodLine(current.period) }}
        </p>
      </header>

      <div
        v-if="isPending"
        class="space-y-4"
      >
        <USkeleton
          v-for="n in 4"
          :key="n"
          class="h-32 w-full"
        />
      </div>

      <p
        v-else-if="!current"
        class="text-muted"
      >
        {{ $t('stats.empty') }}
      </p>

      <template v-else>
        <!-- The answer, then how it comes about. -->
        <section class="space-y-6">
          <p
            v-if="known(current.readers_out, current.visitors)"
            class="headline max-w-2xl text-2xl leading-snug"
          >
            {{ $t('stats.headline', { readers: count(current.readers_out), visitors: count(current.visitors) }) }}
          </p>
          <BalanceFigure
            :title="$t('stats.funnelTitle')"
            :hint="$t('stats.funnelHint')"
            :unit="$t('stats.unitPeople')"
          >
            <BalanceBars
              :rows="funnelRows(current)"
              :total="funnelTotal(current)"
              :withheld="withheld"
              share
            />
          </BalanceFigure>
        </section>

        <section
          v-if="current.outlets.length"
          class="space-y-4"
        >
          <BalanceFigure
            :title="$t('stats.outletsTitle')"
            :hint="$t('stats.outletsHint')"
            :unit="$t('stats.unitArticles')"
          >
            <BalanceBars
              :rows="outletRows(current)"
              :withheld="withheld"
            />
          </BalanceFigure>
          <p
            v-if="known(current.clicks_paywalled)"
            class="text-sm text-muted"
          >
            {{ $t('stats.paywalled', { n: count(current.clicks_paywalled) }) }}
          </p>
        </section>

        <section class="section-bar space-y-6 pt-3">
          <h2 class="section-tag">
            {{ $t('stats.bordersTitle') }}
          </h2>
          <p
            v-if="known(current.clicks_cross_language, current.clicks)"
            class="max-w-2xl leading-relaxed"
          >
            {{ $t('stats.cross', { n: count(current.clicks_cross_language), total: count(current.clicks) }) }}
          </p>
          <div class="grid gap-5 xl:grid-cols-2">
            <BalanceFigure
              :title="$t('stats.zoneTitle')"
              :hint="$t('stats.zoneHint')"
              :unit="$t('stats.unitArticles')"
            >
              <BalanceBars
                :rows="zoneRows(current)"
                :withheld="withheld"
              />
            </BalanceFigure>
            <BalanceFigure
              :title="$t('stats.languageTitle')"
              :hint="$t('stats.languageHint')"
              :unit="$t('stats.unitPeople')"
            >
              <BalanceBars
                :rows="languageRows(current)"
                :withheld="withheld"
              />
            </BalanceFigure>
          </div>
        </section>

        <section
          v-if="data?.months.length"
          class="section-bar space-y-4 pt-3"
        >
          <h2 class="section-tag">
            {{ $t('stats.monthsTitle') }}
          </h2>
          <div class="overflow-x-auto">
            <table class="w-full min-w-[28rem] text-sm">
              <thead>
                <tr class="border-b border-default text-left text-muted">
                  <th class="py-2 pr-4 font-normal">
                    {{ $t('stats.month') }}
                  </th>
                  <th class="py-2 pr-4 text-right font-normal">
                    {{ $t('stats.colVisitors') }}
                  </th>
                  <th class="py-2 pr-4 text-right font-normal">
                    {{ $t('stats.colReadersOut') }}
                  </th>
                  <th class="py-2 text-right font-normal">
                    {{ $t('stats.colArticles') }}
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="month in data.months"
                  :key="month.period.start"
                  class="border-b border-default"
                >
                  <td class="py-2 pr-4">
                    {{ monthName(month.period.start) }}
                  </td>
                  <td class="py-2 pr-4 text-right tabular-nums">
                    {{ count(month.visitors) }}
                  </td>
                  <td class="py-2 pr-4 text-right tabular-nums">
                    {{ count(month.readers_out) }}
                  </td>
                  <td class="py-2 text-right tabular-nums">
                    {{ count(month.clicks) }}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </template>

      <section class="section-rule max-w-2xl space-y-3 pt-5 text-sm leading-relaxed text-muted">
        <p class="eyebrow">
          {{ $t('stats.howTitle') }}
        </p>
        <p>{{ $t('stats.howCount') }}</p>
        <p>{{ $t('stats.howWithheld', { min: minCount, withheld }) }}</p>
        <p class="flex flex-wrap gap-x-5 gap-y-1">
          <NuxtLink
            :to="`${localePath('/impressum')}#datenschutz`"
            class="text-default underline decoration-hairline underline-offset-3 hover:decoration-current"
          >{{ $t('stats.privacy') }}</NuxtLink>
          <a
            v-if="dashboard"
            :href="dashboard"
            target="_blank"
            rel="noopener"
            class="text-default underline decoration-hairline underline-offset-3 hover:decoration-current"
          >{{ $t('stats.dashboard') }}</a>
        </p>
      </section>
    </div>
  </UContainer>
</template>
