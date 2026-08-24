<script setup lang="ts">
import type { Coverage, OutletRead } from '~/client'

/**
 * The sidebar that says who covered this story, and how they are positioned.
 *
 * Every number here is traceable: the lean buckets come from the fög study via
 * `outlet_rating`, the public/private split from ownership research, the
 * regions from the outlets' own languages. Nothing is unbubble's opinion, which
 * is why each block names its source or links to the methodology.
 */
const props = defineProps<{
  coverage?: Coverage
  outlets: OutletRead[]
}>()

const localePath = useLocalePath()

const bySlug = computed(() =>
  Object.fromEntries((props.outlets ?? []).map(outlet => [outlet.slug, outlet]))
)

/** Slug lists from the API turned into names a reader recognises. */
function named(slugs: string[] | undefined) {
  return (slugs ?? []).map(slug => bySlug.value[slug]?.name ?? slug)
}

const buckets = computed(() => {
  const c = props.coverage
  if (!c) return []
  // The five display bands, left to right, then the unrated strip
  // (CLAUDE.md 1.4). Three rows collapsed Blick and the NZZ into one "Links"
  // and one "Rechts" with the poles, which is the flattening the bands exist to
  // undo -- and it disagreed with the bar directly above it.
  const rows = [
    { key: 'very_left', bucket: c.very_left, colour: 'var(--color-lean-very-left)' },
    { key: 'left', bucket: c.left, colour: 'var(--color-lean-left)' },
    { key: 'centre', bucket: c.centre, colour: 'var(--color-lean-centre)' },
    { key: 'right', bucket: c.right, colour: 'var(--color-lean-right)' },
    { key: 'very_right', bucket: c.very_right, colour: 'var(--color-lean-very-right)' },
    { key: 'unrated', bucket: c.unrated, colour: 'var(--color-hairline)' }
  ]
  // flatMap rather than filter so the bucket is narrowed to a value: every
  // field on the generated client type is optional.
  return rows.flatMap(row =>
    row.bucket && row.bucket.newsrooms
      ? [{
          key: row.key,
          colour: row.colour,
          newsrooms: row.bucket.newsrooms,
          outlets: named(row.bucket.outlets)
        }]
      : []
  )
})

const regions = computed(() => {
  const counts = props.coverage?.by_language ?? {}
  const totals = props.coverage?.newsrooms_tracked ?? {}
  return (['de', 'fr', 'it'] as const).map(code => ({
    code,
    count: counts[code] ?? 0,
    // Stated, because the map shades by share and a reader is owed the
    // denominator: "1 of 2" in the Romandie is full coverage, not a trickle.
    total: totals[code] ?? 0
  }))
})

const spread = computed(() => {
  const value = props.coverage?.lean_spread
  return value == null ? null : Math.round(value)
})
</script>

<template>
  <div
    v-if="coverage"
    class="tile divide-y divide-default"
  >
    <div class="space-y-3 p-4">
      <h2 class="eyebrow">
        {{ $t('story.coverageDetails') }}
      </h2>
      <CoverageBar :coverage="coverage" />

      <ul class="space-y-1.5 pt-1">
        <li
          v-for="row in buckets"
          :key="row.key"
          class="flex items-start gap-2 text-xs"
        >
          <span
            class="mt-1 size-2 shrink-0 rounded-full ring-1 ring-inset ring-black/10"
            :style="{ backgroundColor: row.colour }"
            aria-hidden="true"
          />
          <span class="min-w-0 flex-1">
            <span class="font-semibold">{{ $t(`coverage.${row.key}`) }}</span>
            <span class="tabular-nums text-muted"> · {{ row.newsrooms }}</span>
            <span class="block text-muted">{{ row.outlets.join(', ') }}</span>
          </span>
        </li>
      </ul>
    </div>

    <!-- The cross-language dimension, which is the thing no competitor has.
         The map answers it at a glance; the counts say it exactly. -->
    <div class="space-y-3 p-4">
      <h3 class="eyebrow">
        {{ $t('story.languageRegions') }}
      </h3>
      <div class="flex items-center gap-4">
        <RegionMap
          :by-language="coverage.by_language"
          :tracked="coverage.newsrooms_tracked"
          :size="120"
        />
        <ul class="space-y-1 text-xs">
          <li
            v-for="region in regions"
            :key="region.code"
            :class="region.count ? 'text-default' : 'text-muted'"
          >
            <span class="font-semibold tabular-nums">{{ region.count }}</span>
            <span
              v-if="region.total"
              class="tabular-nums text-muted"
            >/{{ region.total }}</span>
            {{ $t('coverage.region_' + region.code) }}
          </li>
        </ul>
      </div>
    </div>

    <div class="space-y-2 p-4">
      <h3 class="eyebrow">
        {{ $t('story.ownership') }}
      </h3>
      <!-- Unlike lean, this is complete for every outlet: ownership is a fact
           we researched rather than a value someone measured. -->
      <ul class="space-y-1 text-xs">
        <li class="flex justify-between gap-2">
          <span>{{ $t('story.publicBroadcaster') }}</span>
          <span class="font-semibold tabular-nums">{{ coverage.public_newsrooms }}</span>
        </li>
        <li class="flex justify-between gap-2">
          <span>{{ $t('story.privatePublishers') }}</span>
          <span class="font-semibold tabular-nums">{{ coverage.private_newsrooms }}</span>
        </li>
      </ul>
    </div>

    <div
      v-if="spread !== null"
      class="space-y-1 p-4"
    >
      <h3 class="eyebrow">
        {{ $t('story.spread') }}
      </h3>
      <p class="text-sm">
        <span class="font-semibold tabular-nums">{{ spread }}</span>
        {{ $t('story.spreadPoints') }}
      </p>
      <p class="text-xs text-muted">
        {{ $t('story.spreadHint') }}
      </p>
    </div>

    <div class="p-4">
      <ULink
        :to="localePath('/methodik')"
        class="text-xs underline"
      >
        {{ $t('story.howWeMeasure') }}
      </ULink>
    </div>
  </div>
</template>
