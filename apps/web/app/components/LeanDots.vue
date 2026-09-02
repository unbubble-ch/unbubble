<script setup lang="ts">
import type { OutletRead } from '~/client'
import type { SpectrumPoint } from '~/utils/spectrum'

/**
 * Who covered a story, by side: one dot per newsroom in three fields --
 * links · Mitte · rechts. unbubble's coverage mark (design decision of
 * 2026-08-28, after the granular spectrum was retired).
 *
 * The unit of the whole product is the newsroom ("7 Artikel, 3 Redaktionen"),
 * and here the newsroom is the glyph: five dots are five newsrooms, seen rather
 * than counted. Two kinds of knowledge stay distinguishable at no cost -- a
 * **filled** dot is a title fög measured (its value against the site's ±15
 * cut), a **hollow** dot is a title unbubble only classified to a side, so a
 * classification never looks like a measurement (CLAUDE.md 1.3). A title with
 * no rating at all appears in none of the three fields; its count is in the
 * hover. Every dot carries the newsroom's name and its source in the hover.
 *
 * An empty field is visibly empty: a short dim dash. It becomes a dotted line
 * only when the server's blind-spot predicate flagged that side
 * (`for_the_left` / `for_the_right`) -- an absence is a claim only when the
 * other side is present (CLAUDE.md 8.2b). The claim is always also text
 * (`sr-only` here, a kicker, a section head or «Was fehlt» beside it).
 *
 * No colour, no bar, no percentages. A three-segment bar is Ground News; three
 * fields of dots are a tally, and a tally is what a count deserves.
 */
const props = defineProps<{
  outlets?: readonly OutletRead[] | null
  /** `Coverage.flags` -- `for_the_left` / `for_the_right` mark a side as a gap. */
  flags?: readonly string[] | null
  size?: 'sm' | 'md' | 'lg'
  /** Field captions beneath (links · Mitte · rechts). */
  labels?: boolean
}>()

const { t } = useI18n()

const model = computed(() => spectrumModel(props.outlets))
const size = computed(() => props.size ?? 'md')
// `maxW` caps the whole tally: callers stretch it with flex-1, and on a
// full-width card the three fields drifted so far apart they stopped reading
// as one element. A tally is one glyph group, not a page-wide axis.
const dims = computed(() => ({
  sm: { dot: 6, gap: 3, perRow: 5, minH: 14, maxW: 210 },
  md: { dot: 8, gap: 4, perRow: 6, minH: 18, maxW: 270 },
  lg: { dot: 11, gap: 5, perRow: 6, minH: 24, maxW: 360 }
}[size.value]))

type Zone = 'left' | 'centre' | 'right'
const ZONES: Zone[] = ['left', 'centre', 'right']

function zoneOf(point: SpectrumPoint): Zone {
  const v = point.value ?? 0
  if (v <= model.value.leftMax) return 'left'
  if (v >= model.value.rightMin) return 'right'
  return 'centre'
}

/** Measured first (most extreme outward), then classified. */
const fields = computed<Record<Zone, SpectrumPoint[]>>(() => {
  const measured = model.value.bins.flatMap(bin => bin.points)
  const out: Record<Zone, SpectrumPoint[]> = { left: [], centre: [], right: [] }
  for (const point of measured) out[zoneOf(point)].push(point)
  out.left.sort((a, b) => (a.value ?? 0) - (b.value ?? 0))
  out.right.sort((a, b) => (b.value ?? 0) - (a.value ?? 0))
  for (const zone of ZONES) out[zone].push(...model.value.editorial[zone])
  return out
})

const counts = computed(() => ({
  left: fields.value.left.length,
  centre: fields.value.centre.length,
  right: fields.value.right.length
}))

const gap = computed(() => ({
  left: (props.flags ?? []).includes('for_the_left'),
  centre: false,
  right: (props.flags ?? []).includes('for_the_right')
}))

function title(point: SpectrumPoint): string {
  if (point.value != null) return `${point.name} · ${formatLean(point.value)} · fög`
  return `${point.name} · ${t(`coverage.${point.side ?? 'centre'}`)} · ${t('spectrum.editorial')}`
}

function fieldTitle(zone: Zone): string {
  const n = counts.value[zone]
  const names = fields.value[zone].map(p => p.name).join(', ')
  const head = `${t(`coverage.${zone}`)}: ${t('story.newsroomCount', { n }, n)}`
  return names ? `${head} — ${names}` : head
}

const aria = computed(() =>
  ZONES.map(z => `${t(`coverage.${z}`)} ${counts.value[z]}`).join(', ')
  + (model.value.unmeasured.length ? ` · ${t('spectrum.unmeasured')} ${model.value.unmeasured.length}` : '')
)
</script>

<template>
  <div
    class="grid grid-cols-3 text-ink-950"
    :style="{ maxWidth: `${dims.maxW}px` }"
    role="img"
    :aria-label="aria"
    :title="model.unmeasured.length ? `${$t('spectrum.unmeasured')}: ${model.unmeasured.map(p => p.name).join(', ')}` : undefined"
  >
    <div
      v-for="(zone, index) in ZONES"
      :key="zone"
      class="flex min-w-0 flex-col items-center justify-center"
      :class="index ? 'border-l border-current/20' : ''"
      :style="{ minHeight: `${dims.minH}px` }"
      :title="fieldTitle(zone)"
    >
      <!-- The tally. Wraps to a second row past `perRow`, centred. -->
      <div
        v-if="fields[zone].length"
        class="flex flex-wrap justify-center"
        :style="{ gap: `${dims.gap}px`, maxWidth: `${dims.perRow * (dims.dot + dims.gap)}px`, padding: `0 ${dims.gap}px` }"
      >
        <i
          v-for="point in fields[zone]"
          :key="point.key"
          class="block rounded-full"
          :class="point.measured ? 'bg-current' : 'border border-current'"
          :style="{ width: `${dims.dot}px`, height: `${dims.dot}px`, borderWidth: point.measured ? 0 : size === 'sm' ? '1.25px' : '1.5px' }"
          :title="title(point)"
        />
      </div>
      <!-- Nobody: a short dim dash, or a dotted one where the absence is a claim. -->
      <span
        v-else
        class="block h-0"
        :class="gap[zone] ? 'w-3/5 border-t-2 border-dotted border-current opacity-60' : 'w-2.5 border-t border-current opacity-35'"
        aria-hidden="true"
      />
      <span
        v-if="gap[zone]"
        class="sr-only"
      >{{ $t(zone === 'left' ? 'spectrum.gapLeft' : 'spectrum.gapRight') }}</span>
      <span
        v-if="labels"
        class="mt-1.5 text-[10.5px] font-semibold uppercase tracking-[0.08em]"
        :class="counts[zone] ? 'opacity-70' : 'opacity-40'"
      >{{ $t(`spectrum.${zone}`) }}<template v-if="gap[zone]"> · {{ $t('spectrum.nobody') }}</template></span>
    </div>
  </div>
</template>
