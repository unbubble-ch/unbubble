<script setup lang="ts">
import { listOutletsQuery } from '~/client/@pinia/colada.gen'

/**
 * Every title unbubble reads, on one axis and in one table.
 *
 * This is the page where a reader learns whom unbubble reads at all, and where
 * the gaps in our own basket lie -- no measured title left of Blick except the
 * WOZ, nothing measured in Italian. That honesty about the basket is a trust
 * argument, so the Spectrum comes first and the table second.
 */
const { t } = useI18n()
const localePath = useLocalePath()
const { data: outlets, isLoading } = useQuery(() => listOutletsQuery())

useSeoMeta({ title: () => t('nav.outlets') })

const sorted = computed(() =>
  [...(outlets.value ?? [])].sort((a, b) => {
    // Measured titles by position, then classified, then unmeasured; alphabetical within.
    const ra = leanRating(a)
    const rb = leanRating(b)
    const ka = ra?.value != null ? 0 : ra?.side === 'left' || ra?.side === 'right' ? 1 : 2
    const kb = rb?.value != null ? 0 : rb?.side === 'left' || rb?.side === 'right' ? 1 : 2
    if (ka !== kb) return ka - kb
    if (ka === 0) return (ra!.value ?? 0) - (rb!.value ?? 0)
    return a.name.localeCompare(b.name)
  })
)

function leanCell(outlet: (typeof sorted.value)[number]): string {
  const rating = leanRating(outlet)
  if (rating?.value != null) return formatLean(rating.value)
  if (rating?.side === 'left' || rating?.side === 'right') return `${t(`coverage.${rating.side}`)}*`
  return '—'
}

function qualityCell(outlet: (typeof sorted.value)[number]): string {
  const rating = qualityRating(outlet.ratings)
  if (!rating || rating.value == null) return '—'
  const max = scaleMax(rating)
  return `${max === 100 ? Math.round(rating.value) : rating.value.toFixed(1).replace('.', ',')} / ${max}`
}

const newsroomCount = computed(() => new Set((outlets.value ?? []).map(o => o.newsroom.id)).size)
const ownerCount = computed(() => new Set((outlets.value ?? []).map(o => o.newsroom.owner.id)).size)
</script>

<template>
  <div class="py-8">
    <header class="max-w-[720px] space-y-3">
      <p class="eyebrow">
        {{ $t('nav.outlets') }}
      </p>
      <h1 class="headline text-3xl sm:text-4xl">
        {{ $t('outlets.title') }}
      </h1>
      <p
        v-if="outlets"
        class="text-[15px] text-muted"
      >
        {{ $t('outlets.lede', { outlets: outlets.length, newsrooms: newsroomCount, owners: ownerCount }) }}
      </p>
    </header>

    <div
      v-if="isLoading"
      class="mt-8 space-y-3"
    >
      <USkeleton
        v-for="n in 6"
        :key="n"
        class="h-10 w-full"
      />
    </div>

    <template v-else-if="outlets">
      <section class="section-rule mt-8 pt-5">
        <p class="eyebrow flex flex-wrap justify-between gap-x-4">
          <span>{{ $t('outlets.spectrumTitle') }}</span>
          <span class="font-medium normal-case tracking-normal">{{ $t('spectrum.legend') }}</span>
        </p>
        <div class="mt-5 max-w-[560px]">
          <LeanDots
            :outlets="outlets"
            size="lg"
            labels
          />
        </div>
        <p class="mt-2 max-w-[720px] text-[12.5px] text-muted">
          {{ $t('outlets.spectrumHint') }}
        </p>
      </section>

      <div class="section-rule mt-10 overflow-x-auto pt-2">
        <table class="w-full min-w-[720px] text-[14px]">
          <thead>
            <tr class="text-left text-[11px] uppercase tracking-[0.08em] text-muted">
              <th class="py-2.5 pr-4 font-semibold">
                {{ $t('outlets.col_title') }}
              </th>
              <th class="py-2.5 pr-4 font-semibold">
                {{ $t('outlets.col_language') }}
              </th>
              <th class="py-2.5 pr-4 font-semibold">
                {{ $t('outlet.newsroom') }}
              </th>
              <th class="py-2.5 pr-4 font-semibold">
                {{ $t('outlet.owner') }}
              </th>
              <th class="py-2.5 pr-4 text-right font-semibold">
                fög
              </th>
              <th class="py-2.5 text-right font-semibold">
                {{ $t('dimension.quality') }}
              </th>
            </tr>
          </thead>
          <tbody class="divide-y divide-default border-t border-default">
            <tr
              v-for="outlet in sorted"
              :key="outlet.id"
            >
              <td class="py-2.5 pr-4">
                <ULink
                  :to="localePath(`/outlet/${outlet.slug}`)"
                  class="inline-flex items-center gap-2 font-semibold hover:underline"
                >
                  <OutletFavicon
                    :src="outlet.favicon_url"
                    :name="outlet.name"
                    :size="18"
                  />
                  {{ outlet.name }}
                </ULink>
                <span
                  v-if="outlet.paywall_model !== 'free'"
                  class="ml-2 border border-default px-1 text-[10px] uppercase tracking-[0.06em] text-muted"
                >{{ $t('story.paywalled') }}</span>
              </td>
              <td class="py-2.5 pr-4 uppercase text-muted">
                {{ outlet.language }}
              </td>
              <td class="py-2.5 pr-4 text-muted">
                {{ outlet.newsroom.name }}
              </td>
              <td class="py-2.5 pr-4 text-muted">
                <ULink
                  :to="localePath(`/publisher/${outlet.newsroom.owner.slug}`)"
                  class="hover:text-default hover:underline"
                >{{ outlet.newsroom.owner.name }}</ULink>
              </td>
              <td class="py-2.5 pr-4 text-right tabular-nums">
                {{ leanCell(outlet) }}
              </td>
              <td class="py-2.5 text-right tabular-nums">
                {{ qualityCell(outlet) }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="mt-3 text-[12px] text-muted">
        * {{ $t('outlet.ownJudgement') }}
      </p>
    </template>
  </div>
</template>
