<script setup lang="ts">
import regions from '~/assets/geo/language-regions.json'

/**
 * Where in Switzerland a story was covered.
 *
 * Real canton geometry, grouped into the three language regions and simplified
 * at build time by `tools/geo/build_language_regions.py`. It was hand-drawn
 * before, which was legible but was an impression of the country rather than
 * the country. On a site about Swiss media the outline is worth getting right.
 *
 * Three steps, read like a weather map: pale where a region did not cover the
 * story, mid for one newsroom, solid for several. A glance then answers the
 * question this product exists for — did the other language regions report
 * this at all?
 *
 * The base map is CC BY-SA; the credit lives on the methodology page and the
 * machine-readable provenance travels inside the generated asset.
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
const height = computed(() => Math.round(size.value * (regions.height / regions.width)))

const ORDER = ['de', 'fr', 'it'] as const

function count(code: string) {
  return props.byLanguage?.[code] ?? 0
}

function tone(code: string) {
  const n = count(code)
  if (props.onDark) {
    if (n === 0) return 'rgba(255,255,255,0.16)'
    if (n === 1) return 'rgba(255,255,255,0.5)'
    return '#ffffff'
  }
  if (n === 0) return 'var(--color-hairline)'
  if (n === 1) return 'var(--color-pine-300)'
  return 'var(--color-pine-800)'
}

const shape = regions.paths as Record<string, string>

/** The uncovered tone, also used for the base layer under the regions. */
const baseTone = computed(() => tone('none'))
const paths = computed(() => ORDER.map(code => ({ code, d: shape[code] ?? '' })))
</script>

<template>
  <svg
    :width="size"
    :height="height"
    :viewBox="`0 0 ${regions.width} ${regions.height}`"
    role="img"
    :aria-label="$t('coverage.mapLabel')"
    class="shrink-0"
  >
    <!-- The country, painted underneath. The three regions are simplified
         independently, so their shared borders can disagree by a fraction of a
         unit; over this base such a gap shows a neutral tone instead of a white
         crack through the middle of the country. -->
    <path
      :d="shape.country"
      :fill="baseTone"
      fill-rule="evenodd"
    />
    <!-- The seam is drawn in the surface colour, because the regions must stay
         distinguishable even when all three carry the same tone — otherwise a
         story covered everywhere reads as one undivided shape and the point of
         the map is lost. non-scaling-stroke keeps it one hairline wide whether
         this renders at 36px in a tile or 180px on a story page; a scaled
         stroke would vanish at the first size and fatten into a border at the
         second. -->
    <!-- Native <title>, not UTooltip: the latter renders a wrapper element,
         which is not valid inside an <svg>. -->
    <g
      v-for="region in paths"
      :key="region.code"
    >
      <path
        :d="region.d"
        :fill="tone(region.code)"
        fill-rule="evenodd"
        :stroke="onDark ? 'var(--color-pine-900)' : 'var(--color-surface)'"
        stroke-width="0.9"
        stroke-linejoin="round"
        vector-effect="non-scaling-stroke"
      />
      <title>{{ $t('coverage.region_' + region.code) }}: {{ count(region.code) }}</title>
    </g>
  </svg>
</template>
