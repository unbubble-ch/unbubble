<script setup lang="ts">
import { listOutletsQuery } from '~/client/@pinia/colada.gen'

/**
 * Every title unbubble reads, on one axis and in one table.
 *
 * This is the page where a reader learns whom unbubble reads at all, and where
 * the gaps in our own basket lie -- no measured title left of Blick except the
 * WOZ, nothing measured in Italian. That honesty about the basket is a trust
 * argument, so the Spectrum comes first and the table second.
 *
 * The table says only what a reader scans for (owner, 2026-09-07): title,
 * language, newsroom, owner, and the side of the cut -- links, Mitte, rechts.
 * The fög value, the quality score and their citations live on the title's
 * own page, where there is room to say where each number comes from.
 */
const { t } = useI18n()
const localePath = useLocalePath()
const { data: outlets, isPending } = useQuery(() =>
  transportIndependentQuery(listOutletsQuery())
)

useSeoMeta({ title: () => t('nav.outlets') })

type Side = 'left' | 'centre' | 'right' | 'unmeasured'
const ORDER: Record<Side, number> = { left: 0, centre: 1, right: 2, unmeasured: 3 }

/** Which side of the cut a title sits on, measured or classified; the same rule the tally draws. */
function sideOf(outlet: NonNullable<typeof outlets.value>[number]): Side {
  const rating = leanRating(outlet)
  if (rating?.value != null) {
    if (rating.value <= (outlet.lean_left_max ?? -15)) return 'left'
    if (rating.value >= (outlet.lean_right_min ?? 15)) return 'right'
    return 'centre'
  }
  if (rating?.side === 'left' || rating?.side === 'right' || rating?.side === 'centre') return rating.side
  return 'unmeasured'
}

/** Left to right, unmeasured last; alphabetical within a side. */
const sorted = computed(() =>
  [...(outlets.value ?? [])].sort((a, b) => {
    const order = ORDER[sideOf(a)] - ORDER[sideOf(b)]
    return order !== 0 ? order : a.name.localeCompare(b.name)
  })
)

function sideLabel(outlet: NonNullable<typeof outlets.value>[number]): string {
  const side = sideOf(outlet)
  return side === 'unmeasured' ? t('spectrum.unmeasured') : t(`coverage.${side}`)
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
      v-if="isPending"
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
        <p class="eyebrow">
          {{ $t('outlets.spectrumTitle') }}
        </p>
        <div class="mt-5 max-w-[560px]">
          <LeanDots
            :outlets="outlets"
            size="lg"
            labels
          />
        </div>
        <!-- The legend is the whole explanation; every dot names its
             newsroom on hover. -->
        <p class="mt-3 text-xs text-muted">
          {{ $t('spectrum.legend') }}
        </p>
      </section>

      <div class="section-rule mt-10 overflow-x-auto pt-2">
        <table class="w-full min-w-[640px] text-[14px]">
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
              <th class="py-2.5 text-right font-semibold">
                {{ $t('outlets.col_position') }}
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
              <td
                class="py-2.5 text-right"
                :class="sideOf(outlet) === 'unmeasured' ? 'text-muted' : 'text-default'"
              >
                {{ sideLabel(outlet) }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
  </div>
</template>
