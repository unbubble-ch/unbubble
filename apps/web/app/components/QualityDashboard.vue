<script setup lang="ts">
/**
 * Everything MQR published about one brand, as bars.
 *
 * The page previously showed a single star rating derived from Gesamtqualität
 * and threw the rest of the row away — rank, the two other sub-scores, and the
 * year-on-year change were all sitting in a committed file, unused.
 *
 * The three scores are drawn on one shared 0–100 axis so they can be compared
 * with each other, which is the only comparison the study supports: they are
 * three angles on one brand, not three independent findings. The delta is shown
 * as a signed number rather than an arrow glyph, because -0.2 and -3.9 both
 * point down and only one of them means anything.
 */
const props = defineProps<{
  detail: {
    rank?: number | null
    reporting?: number | null
    overall?: number | null
    perception?: number | null
    change_reporting?: number | null
    change_overall?: number | null
    measured_title?: string | null
  }
}>()

const bars = computed(() => [
  { key: 'reporting', value: props.detail.reporting, change: props.detail.change_reporting },
  { key: 'overall', value: props.detail.overall, change: props.detail.change_overall },
  { key: 'perception', value: props.detail.perception, change: null }
].filter(bar => typeof bar.value === 'number'))

const fmt = (n: number) => (n > 0 ? `+${n.toFixed(1)}` : n.toFixed(1))
</script>

<template>
  <div class="space-y-3">
    <div
      v-for="bar in bars"
      :key="bar.key"
      class="space-y-1"
    >
      <div class="flex items-baseline justify-between gap-2 text-sm">
        <span>{{ $t(`mqr.${bar.key}`) }}</span>
        <span class="flex items-baseline gap-2">
          <span class="font-semibold tabular-nums">{{ bar.value }}</span>
          <span
            v-if="typeof bar.change === 'number'"
            class="text-xs tabular-nums"
            :class="bar.change > 0 ? 'text-[var(--color-pine-700)]' : 'text-muted'"
            :title="$t('mqr.changeHint')"
          >{{ fmt(bar.change) }}</span>
        </span>
      </div>
      <!-- One shared 0–100 axis: these are three angles on one brand and are
           meant to be read against each other. -->
      <div class="h-2 w-full overflow-hidden rounded-full bg-[var(--color-hairline)]">
        <div
          class="h-full rounded-full bg-[var(--color-pine-600)]"
          :style="{ width: `${bar.value}%` }"
        />
      </div>
    </div>
    <p
      v-if="detail.rank"
      class="text-xs text-muted"
    >
      {{ $t('mqr.rank', { rank: detail.rank }) }}
    </p>
  </div>
</template>
