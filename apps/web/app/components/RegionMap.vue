<script setup lang="ts">
/**
 * Where in Switzerland a story was covered.
 *
 * Simplified, but traced to read as the country rather than as three blobs:
 * the Geneva arm reaching south-west, the flat northern border, Graubünden
 * stretching east, Ticino hanging below the Alps. The internal boundaries
 * follow the actual language border — the Röstigraben running south from Biel
 * through Fribourg into Valais, and the Alpine ridge above Ticino.
 *
 * Three steps, read like a weather map: pale where a region did not cover the
 * story, mid for one newsroom, solid for several. A glance then answers the
 * question this product exists for — did the other language regions report
 * this at all?
 */
const props = defineProps<{
  /** Newsrooms per language code, e.g. { de: 5, fr: 2 }. */
  byLanguage?: Record<string, number>
  size?: number
  /** Inverts the scale for the deep green ground, where a dark-green fill is
      invisible against the background. */
  onDark?: boolean
}>()

const size = computed(() => props.size ?? 56)

function count(code: string) {
  return props.byLanguage?.[code] ?? 0
}

function tone(code: string) {
  const n = count(code)
  if (props.onDark) {
    if (n === 0) return 'rgba(255,255,255,0.18)'
    if (n === 1) return 'rgba(255,255,255,0.52)'
    return '#ffffff'
  }
  if (n === 0) return 'var(--color-hairline)'
  if (n === 1) return 'var(--color-pine-300)'
  return 'var(--color-pine-800)'
}

const regions = [
  {
    // Deutschschweiz: the whole north and east, Basel across to the Engadin.
    code: 'de',
    d: 'M28 13 L34 7 L44 5 L50 2 L58 6 L70 8 L80 12 L92 22 L97 30 '
      + 'L90 40 L80 44 L74 40 L52 36 L38 36 L34 26 L30 17 Z'
  },
  {
    // Romandie: the west, and the Valais arm down to the Geneva tip.
    code: 'fr',
    d: 'M28 13 L30 17 L34 26 L38 36 L36 44 L26 50 L14 50 L3 47 '
      + 'L8 38 L14 30 L20 22 Z'
  },
  {
    // Ticino: south of the Alpine ridge, narrowing to Chiasso.
    code: 'it',
    d: 'M52 36 L74 40 L72 43 L66 52 L60 60 L54 50 L48 40 Z'
  }
]
</script>

<template>
  <svg
    :width="size"
    :height="Math.round(size * 0.62)"
    viewBox="0 0 100 62"
    role="img"
    :aria-label="$t('coverage.mapLabel')"
    class="shrink-0"
  >
    <!-- The seam between regions is drawn in the surface colour and kept
         thick enough to stay visible when all three share a tone: otherwise a
         story covered everywhere reads as one undivided shape and the whole
         point of the map is lost. -->
    <!-- Native <title>, not UTooltip: the latter renders a wrapper element,
         which is not valid inside an <svg>. -->
    <g
      v-for="region in regions"
      :key="region.code"
    >
      <path
        :d="region.d"
        :fill="tone(region.code)"
        :stroke="onDark ? 'var(--color-pine-900)' : 'var(--color-surface)'"
        stroke-width="1.6"
        stroke-linejoin="round"
      />
      <title>{{ $t('coverage.region_' + region.code) }}: {{ count(region.code) }}</title>
    </g>
  </svg>
</template>
