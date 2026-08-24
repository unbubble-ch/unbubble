<script setup lang="ts">
import type { RatingRead } from '~/client'

/**
 * A measured left-right position, on the scale it was measured on.
 *
 * "+17" is not readable. It carries no sign of what the range is, where the
 * middle sits, or whether 17 is a lot — and a reader who has not read the fög
 * study has no way to find out from the number alone. The same value as a marker
 * on a labelled axis answers all three at a glance.
 *
 * The band boundaries are drawn where unbubble actually places them (served by
 * settings, served on the rating's own `lean` bucket) rather than at some visual
 * thirds, because a reader comparing the marker to the "Mitte" band should be
 * seeing the same cut the site used to bucket it.
 *
 * the API, not assumed here).
 *
 * The scale is the study's full -100..+100 even though the Swiss titles occupy
 * roughly -79..+59. Compressing to the observed range would make Weltwoche look
 * like the right-hand extreme of the possible rather than of the measured, which
 * is a different and much stronger claim than the study makes.
 */
const props = defineProps<{
  rating: RatingRead
  /** Where the site cuts the scale, for the band edges. Served, never assumed. */
  leftMax?: number
  rightMin?: number
  moderateLeftMax?: number
  moderateRightMin?: number
}>()

const MIN = -100
const MAX = 100

/**
 * No local default. A fallback of +/-10 is exactly what left the axis shaded at
 * ten after the cut moved to fifteen, so an outlet badged "Mitte" sat inside a
 * band drawn as "links". When the boundaries are not supplied the bands are not
 * drawn at all -- the axis and the marker still tell the truth, and an absent
 * band is better than one in the wrong place.
 *
 * Five zones rather than one shaded middle, matching the bands every other
 * surface now uses (CLAUDE.md 1.4): with one wide centre stripe an outlet badged
 * "Links" sat inside the part of the axis drawn as the centre.
 */
const bands = computed(() => {
  const { leftMax, rightMin, moderateLeftMax, moderateRightMin } = props
  if (leftMax === undefined || rightMin === undefined) return null
  if (moderateLeftMax === undefined || moderateRightMin === undefined) return null
  const edges = [MIN, leftMax, moderateLeftMax, moderateRightMin, rightMin, MAX]
  const tones = [
    '--color-lean-very-left',
    '--color-lean-left',
    '--color-lean-centre',
    '--color-lean-right',
    '--color-lean-very-right'
  ]
  return tones.map((token, i) => ({
    key: token,
    start: pct(edges[i]!),
    width: pct(edges[i + 1]!) - pct(edges[i]!),
    colour: `var(${token})`
  }))
})

/** Percent along the axis, clamped so a stray value cannot escape the track. */
const pct = (value: number) =>
  Math.min(100, Math.max(0, ((value - MIN) / (MAX - MIN)) * 100))

const position = computed(() => pct(props.rating.value))

/** Signed, because the sign is the direction and dropping it loses the point. */
const shown = computed(() =>
  props.rating.value > 0 ? `+${props.rating.value}` : String(props.rating.value)
)
</script>

<template>
  <div class="space-y-2">
    <div class="relative h-8">
      <!-- The track, with the centre band marked where the site actually cuts
           it. -->
      <div class="absolute inset-x-0 top-3 h-2 overflow-hidden rounded-full bg-[var(--color-hairline)]">
        <div
          v-for="band in bands ?? []"
          :key="band.key"
          class="absolute inset-y-0 opacity-70"
          :style="{ left: `${band.start}%`, width: `${band.width}%`, background: band.colour }"
        />
      </div>
      <!-- Zero, so "the middle" is a place on the axis and not an impression. -->
      <div
        class="absolute top-2 h-4 w-px bg-[var(--color-pine-400)]"
        style="left: 50%"
      />
      <!-- The measurement. -->
      <div
        class="absolute top-0 flex -translate-x-1/2 flex-col items-center"
        :style="{ left: `${position}%` }"
        :title="`${shown} (${rating.scale})`"
      >
        <span class="text-[11px] font-semibold tabular-nums leading-none">{{ shown }}</span>
        <span class="mt-0.5 size-3 rounded-full bg-[var(--color-pine-700)] ring-2 ring-white" />
      </div>
    </div>
    <div class="flex justify-between text-[11px] text-muted">
      <span>−100 {{ $t('coverage.left') }}</span>
      <span>{{ $t('coverage.centre') }}</span>
      <span>{{ $t('coverage.right') }} +100</span>
    </div>
  </div>
</template>
