<script setup lang="ts">
import { LANGUAGES } from '#shared/domain/locales'
import regions from '~/assets/geo/language-regions.json'

/**
 * Where in Switzerland a story was covered.
 *
 * Real canton geometry, grouped into the three language regions and simplified
 * at build time by `tools/geo/build_language_regions.py` (docs/decisions/0008).
 *
 * The shading is a *share*, not a count: how much of what unbubble follows in
 * that region picked the story up. That distinction matters more than it looks.
 * The German-speaking region carries several times as many tracked newsrooms as
 * the Romandie or the Svizzera italiana, so shading by raw count would leave the
 * Romandie pale even when every title we follow there covered the story —
 * presenting a gap in our source list as indifference in Suisse romande. Six
 * steps, because three could not tell "one of seven" from "five of seven".
 *
 * The denominator is `Coverage.newsrooms_tracked`, served per story. It is not
 * a constant on this side: the tracked set has grown twice since launch (the two
 * Romandie mastheads alone doubled the French denominator), and a copy here
 * would go stale silently — the map would keep drawing, one shade too dark, with
 * nothing to notice. A region with no served total is drawn as fully covered
 * rather than guessed at.
 */
const props = defineProps<{
  /** Newsrooms per language code that covered the story, e.g. { de: 5, fr: 2 }. */
  byLanguage?: Record<string, number>
  /** Newsrooms unbubble tracks per region: the denominator. */
  tracked?: Record<string, number>
  size?: number
  /** Inverts the scale for a dark ground, where dark fills vanish. */
  onDark?: boolean
  /**
   * Three tones instead of six, for the 40-px map on a card: at that size six
   * greys collapse into two anyway, and what a reader needs from a thumbnail is
   * whether a region reported at all, and whether most of it did.
   */
  compact?: boolean
}>()

const size = computed(() => props.size ?? 56)
const height = computed(() => Math.round(size.value * (regions.height / regions.width)))

/** Light to dark. Step 0 is "no newsroom here reported it". */
const STEPS = [
  'var(--color-hairline)',
  'var(--color-ink-200)',
  'var(--color-ink-400)',
  'var(--color-ink-700)',
  'var(--color-ink-900)',
  'var(--color-ink-950)'
]
const STEPS_ON_DARK = [
  'rgba(255,255,255,0.14)',
  'rgba(255,255,255,0.30)',
  'rgba(255,255,255,0.45)',
  'rgba(255,255,255,0.62)',
  'rgba(255,255,255,0.82)',
  'var(--color-paper)'
]

function covering(code: string) {
  return props.byLanguage?.[code] ?? 0
}

function step(code: string) {
  const covered = covering(code)
  if (covered <= 0) return 0
  const total = props.tracked?.[code] ?? covered
  const share = total > 0 ? Math.min(1, covered / total) : 1
  // Any coverage at all is at least step 1, so "one of seven" never renders as
  // "nobody".
  return Math.max(1, Math.ceil(share * (STEPS.length - 1)))
}

const STEPS_COMPACT = [
  'var(--color-hairline)',
  'var(--color-ink-400)',
  'var(--color-ink-950)'
]
const STEPS_COMPACT_ON_DARK = [
  'rgba(255,255,255,0.18)',
  'rgba(255,255,255,0.5)',
  'var(--color-paper)'
]

function tone(code: string) {
  if (props.compact) {
    const steps = props.onDark ? STEPS_COMPACT_ON_DARK : STEPS_COMPACT
    const covered = covering(code)
    if (covered <= 0) return steps[0]
    const total = props.tracked?.[code] ?? covered
    return steps[total > 0 && covered / total >= 0.5 ? 2 : 1]
  }
  return (props.onDark ? STEPS_ON_DARK : STEPS)[step(code)]
}

const baseTone = computed(() => {
  if (!props.onDark) return STEPS[0]
  return props.compact ? STEPS_COMPACT_ON_DARK[0] : STEPS_ON_DARK[0]
})

/** The region under the pointer, named in a label above the map. */
const hovered = ref<string | null>(null)
const hoverLabel = computed(() => {
  const region = paths.value.find(r => r.code === hovered.value)
  if (!region) return null
  return `${t('coverage.region_' + region.code)} · ${t('coverage.regionCount', { covering: region.covering, tracked: region.tracked }, region.covering)}`
})
const { t } = useI18n()

const paths = computed(() =>
  LANGUAGES.map(code => ({
    code,
    covering: covering(code),
    tracked: props.tracked?.[code] ?? 0
  }))
)
</script>

<template>
  <!-- The label is HTML beside the SVG, not a <title> inside it: the native
       tooltip appears after a second and cannot be styled, and the point of
       the hover is to read the region and its count at once. -->
  <span
    class="relative inline-flex shrink-0"
    @mouseleave="hovered = null"
  >
    <span
      v-if="hoverLabel"
      class="tip-bubble"
      :class="onDark ? 'tip-bubble--paper' : ''"
    >{{ hoverLabel }}</span>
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
      <use
        :href="`#${regionShapeId('country')}`"
        :fill="baseTone"
      />
      <!-- The seam is drawn in the surface colour, because the regions must stay
           distinguishable even when all three carry the same tone — otherwise a
           story covered everywhere reads as one undivided shape and the point of
           the map is lost. non-scaling-stroke keeps it one hairline wide whether
           this renders at 36px in a tile or 180px on a story page. The
           geometry, with the stroke join and non-scaling-stroke, is written
           once per page by RegionMapShapes; each map only references it with
           its own fills. -->
      <use
        v-for="region in paths"
        :key="region.code"
        :href="`#${regionShapeId(region.code)}`"
        :fill="tone(region.code)"
        :stroke="onDark ? 'var(--color-ink-950)' : 'var(--color-surface)'"
        stroke-width="0.9"
        @mouseenter="hovered = region.code"
      >
        <title>{{ $t('coverage.region_' + region.code) }}</title>
      </use>
    </svg>
  </span>
</template>
