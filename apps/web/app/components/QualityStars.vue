<script setup lang="ts">
import type { RatingRead } from '~/client'

/**
 * The fög Jahrbuch quality score, as stars.
 *
 * Same rule as every other rating on this site: unbubble does not say a
 * newsroom is good, the study does, and the citation travels with the number
 * (CLAUDE.md 1.3). The stars are a reading aid for a 0-10 score, so the exact
 * value, the scale and the measured title are all in the tooltip -- a reader
 * who wants to know what "three and a half stars" rests on can find out in one
 * hover, and nobody has to decode a bare "6,6" to get the gist.
 *
 * An outlet with no score renders nothing at all. The Jahrbuch table covers the
 * press and online press, so SRF, RTS and RSI are simply absent from it;
 * inventing a middling score for them would be far worse than a blank space,
 * and a visible "unrated" chip on three of eleven cards would imply a
 * shortcoming that belongs to our data, not to those newsrooms.
 */
const props = defineProps<{
  rating?: RatingRead | null
  /** Stars only, for dense rows. */
  compact?: boolean
}>()

const STARS = 5

/**
 * The top of each study's own scale.
 *
 * Two studies back this score. MQR publishes 0-100 and covers the
 * broadcasters; the fög Jahrbuch publishes 0-10 and is used only where MQR has
 * no row. Normalising by the scale named in the rating keeps them comparable
 * without inventing a conversion nobody published -- and the tooltip always
 * shows the real number against its real scale, so nothing here asserts a
 * value that was not measured.
 */
const SCALE_MAX: Record<string, number> = {
  mqr_0_100: 100,
  foeg_qualitaetsscore_0_10: 10
}

const max = computed(() => SCALE_MAX[props.rating?.scale ?? ''] ?? 10)

/** Mapped onto five stars in halves: 71 of 100 becomes three and a half. */
const filled = computed(() => {
  const value = props.rating?.value
  if (value == null) return 0
  const share = Math.min(1, Math.max(0, value / max.value))
  return Math.round(share * STARS * 2) / 2
})

/**
 * How full each of the five stars is, as a fraction.
 *
 * Drawn with the ★ glyph rather than an icon. Lucide's star is a stroke shape
 * and Nuxt Icon renders it as a CSS mask, so `fill-current` does nothing and a
 * "filled" star still read as an outline -- the whole scale was illegible at
 * 12px. A text glyph is solid by definition and takes its colour from `color`.
 * Clipping a coloured copy over a grey one also makes a half star exactly
 * half, rather than however much of the shape an icon happens to draw.
 */
const fractions = computed(() =>
  Array.from({ length: STARS }, (_, index) =>
    Math.min(1, Math.max(0, filled.value - index))
  )
)

/** The study's own number, never a converted one: "71", "5,5". */
const shownValue = computed(() => {
  const value = props.rating?.value
  if (value == null) return null
  return max.value === 100 ? String(Math.round(value)) : value.toFixed(1).replace('.', ',')
})

/** "71/100", "5,5/10" -- the number is meaningless without the scale beside it,
 * because two studies back this dimension and 70 and 7,0 are the same score. */
const score = computed(() =>
  shownValue.value === null ? null : `${shownValue.value}/${max.value}`
)
</script>

<template>
  <UTooltip
    v-if="rating && score"
    :delay-duration="150"
  >
    <span
      class="inline-flex items-center gap-px align-middle"
      :aria-label="$t('outlet.qualityAria', { value: shownValue, max })"
    >
      <span
        v-for="(fraction, index) in fractions"
        :key="index"
        class="relative inline-block leading-none"
        aria-hidden="true"
      >
        <span class="text-[var(--color-hairline)]">★</span>
        <span
          class="absolute inset-0 overflow-hidden text-[var(--color-pine-600)]"
          :style="{ width: `${fraction * 100}%` }"
        >★</span>
      </span>
    </span>
    <template #content>
      <div class="max-w-xs space-y-1 text-xs">
        <p>{{ $t('outlet.qualityScore', { score }) }}</p>
        <p class="text-muted">
          {{ $t('outlet.accordingTo', {
            study: rating.citation.study,
            year: rating.citation.year
          }) }}
        </p>
        <p class="text-muted">
          {{ $t('outlet.measuredTitle', { title: rating.citation.measured_title }) }}
        </p>
      </div>
    </template>
  </UTooltip>
</template>
