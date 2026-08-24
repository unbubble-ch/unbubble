<script setup lang="ts">
import type { Coverage } from '~/client'

/**
 * The political spectrum of a story's coverage, as a labelled bar.
 *
 * Percentages are of the *rated* newsrooms and are printed inside their own
 * segments — an unlabelled multi-colour line turned out to say nothing to a
 * reader, however accurate it was.
 *
 * The unrated count is stated beside the bar rather than being a fourth
 * segment. fög measured no Italian-language title and did not measure Watson
 * under that name, so a well-covered story can still be largely unmeasured.
 * Putting that in the bar muddied the spectrum; dropping it silently would
 * turn an honest gap into an implied claim. So: out of the bar, still on the
 * page.
 */
const props = defineProps<{
  coverage?: Coverage
  /** Hides the caption for dense rows where there is no room for it. */
  compact?: boolean
}>()

/**
 * Five bands, not three (CLAUDE.md 1.4).
 *
 * Cutting the scale only at the extremes put eight of eleven tracked outlets in
 * one middle bucket, so the bar flattened exactly where Swiss media differ and
 * a great many stories read as "centre and right only". The moderate bands are
 * lighter shades of their own side rather than new hues, so the whole thing
 * still reads as one axis running left to right.
 */
const LABELS: Record<string, string> = {
  very_left: 'LL',
  left: 'L',
  centre: 'C',
  right: 'R',
  very_right: 'RR'
}

const BANDS = [
  ['very_left', 'very_left_share', '--color-lean-very-left'],
  ['left', 'left_share', '--color-lean-left'],
  ['centre', 'centre_share', '--color-lean-centre'],
  ['right', 'right_share', '--color-lean-right'],
  ['very_right', 'very_right_share', '--color-lean-very-right']
] as const

const segments = computed(() => {
  const c = props.coverage
  if (!c) return []
  return BANDS.map(([key, shareKey, token]) => ({
    key,
    share: (c[shareKey] as number | undefined) ?? 0,
    outlets: (c[key as keyof typeof c] as { outlets?: string[] } | undefined)?.outlets ?? [],
    colour: `var(${token})`
  })).filter(segment => segment.share > 0)
})

const unrated = computed(() => props.coverage?.unrated?.newsrooms ?? 0)
const rated = computed(() =>
  BANDS.reduce((total, [key]) => {
    const bucket = props.coverage?.[key as keyof NonNullable<typeof props.coverage>] as
      | { newsrooms?: number }
      | undefined
    return total + (bucket?.newsrooms ?? 0)
  }, 0)
)
</script>

<template>
  <div
    v-if="segments.length"
    class="space-y-1"
  >
    <div class="flex h-[18px] w-full overflow-hidden rounded-md text-[10px] font-bold leading-none text-white">
      <div
        v-for="segment in segments"
        :key="segment.key"
        class="flex h-full items-center justify-center overflow-hidden"
        :style="{ width: `${segment.share}%`, backgroundColor: segment.colour }"
        :title="`${$t('coverage.' + segment.key)}: ${segment.outlets.join(', ')}`"
      >
        <!-- Only labelled where the segment is wide enough to hold the text;
             a clipped "R 1..." is worse than a bare colour. -->
        <span
          v-if="segment.share >= 18"
          class="tabular-nums whitespace-nowrap px-1"
        >{{ LABELS[segment.key] }} {{ segment.share }}%</span>
      </div>
    </div>

    <p
      v-if="!compact"
      class="text-[11px] text-muted"
    >
      {{ $t('coverage.basis', { rated }, rated) }}<template v-if="unrated">
        · {{ $t('coverage.unratedCount', { n: unrated }) }}
      </template>
    </p>
  </div>
</template>
