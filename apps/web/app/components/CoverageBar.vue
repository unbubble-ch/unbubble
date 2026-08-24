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

const LABELS: Record<string, string> = { left: 'L', centre: 'C', right: 'R' }

const segments = computed(() => {
  const c = props.coverage
  if (!c) return []
  return [
    {
      key: 'left',
      share: c.left_share ?? 0,
      outlets: c.left?.outlets ?? [],
      colour: 'var(--color-lean-left)'
    },
    {
      key: 'centre',
      share: c.centre_share ?? 0,
      outlets: c.centre?.outlets ?? [],
      colour: 'var(--color-lean-centre)'
    },
    {
      key: 'right',
      share: c.right_share ?? 0,
      outlets: c.right?.outlets ?? [],
      colour: 'var(--color-lean-right)'
    }
  ].filter(segment => segment.share > 0)
})

const unrated = computed(() => props.coverage?.unrated?.newsrooms ?? 0)
const rated = computed(() =>
  (props.coverage?.left?.newsrooms ?? 0)
  + (props.coverage?.centre?.newsrooms ?? 0)
  + (props.coverage?.right?.newsrooms ?? 0)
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
