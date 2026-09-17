<script setup lang="ts">
import { formatLean, spectrumModel, zoneOf, type SpectrumPoint } from '#shared/domain/spectrum'
import { isBlindSpot } from '#shared/domain/flags'
import type { OutletRead } from '~/client'

/**
 * Who covered a story, by side: one dot per newsroom in three fields --
 * links · Mitte · rechts. unbubble's coverage mark (design decision of
 * 2026-08-28, after the granular spectrum was retired).
 *
 * The unit of the whole product is the newsroom ("7 Artikel, 3 Redaktionen"),
 * and here the newsroom is the glyph: five dots are five newsrooms, seen rather
 * than counted. Every dot is filled, because in a tally a mark means "this
 * newsroom reported". A hollow dot for a title unbubble classified itself was
 * read by testers as an *unfilled* one -- an unchecked box, a newsroom on that
 * side that stayed silent -- which inverts the one fact the tally exists to
 * carry. Where the classification comes from is a property of the newsroom,
 * not of its coverage, so it is said in words in the hover, in the legend
 * under the instrument, and in full on the newsroom's own page
 * (docs/product.md 1.3) -- never by weakening the mark. A title with no rating
 * at all appears in none of the three fields; its count is in the hover.
 *
 * An empty field is visibly empty: a short dim dash, the same dash whether or
 * not the server's blind-spot predicate flagged that side. A dotted variant
 * for flagged sides was tried and dropped (owner, 2026-09-07): beside a plain
 * dash on the other side it read as a third kind of mark, not as emphasis.
 * The claim stays where it is legible -- the section head, the caption
 * («links · niemand»), «Was fehlt», and `sr-only` text here.
 *
 * Every dot names its newsroom and side on hover (`.tip`), so the tally can
 * be read, not only counted.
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

/** Measured first (most extreme outward), then classified. */
const fields = computed<Record<Zone, SpectrumPoint[]>>(() => {
  const measured = model.value.bins.flatMap(bin => bin.points)
  const out: Record<Zone, SpectrumPoint[]> = { left: [], centre: [], right: [] }
  for (const point of measured) out[zoneOf(point, model.value)].push(point)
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
  left: isBlindSpot(props.flags, 'left'),
  centre: false,
  right: isBlindSpot(props.flags, 'right')
}))

/**
 * «NZZ · rechts · +20» for a measured title, «Le Courrier · links · Einstufung
 * unbubble, ohne Zahl» for one we classified ourselves. Since the dots no
 * longer differ, this is where the two kinds of knowledge stay apart, in the
 * same words the Spectrum uses on the newsroom's own page.
 */
function title(point: SpectrumPoint): string {
  const side = t(`coverage.${zoneOf(point, model.value)}`)
  if (point.value != null) return `${point.name} · ${side} · ${formatLean(point.value)}`
  return `${point.name} · ${side} · ${t('spectrum.editorial')}`
}

function fieldTitle(zone: Zone): string {
  const n = counts.value[zone]
  const names = fields.value[zone].map(p => p.name).join(', ')
  const side = t(`coverage.${zone}`)
  const head = `${side}: ${t('story.newsroomCount', { n }, n)}`
  return names ? `${head} — ${names}` : head
}

/**
 * The whole tally in one sentence. `role="img"` makes it a leaf of the
 * accessibility tree, so nothing inside it is read out -- the gap this product
 * exists to show has to be part of the label itself, or a screen reader gets
 * the three counts and never learns that a side is empty.
 */
const aria = computed(() => {
  const parts = ZONES.map((zone) => {
    const side = t(`coverage.${zone}`)
    return `${side} ${counts.value[zone]}`
  })
  const tail: string[] = []
  if (model.value.unmeasured.length) tail.push(`${t('spectrum.unmeasured')} ${model.value.unmeasured.length}`)
  for (const zone of ZONES) {
    if (gap.value[zone]) tail.push(t(zone === 'left' ? 'spectrum.gapLeft' : 'spectrum.gapRight'))
  }
  return [parts.join(', '), ...tail].join(' · ')
})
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
          class="tip block rounded-full bg-current"
          :style="{ width: `${dims.dot}px`, height: `${dims.dot}px` }"
          :data-tip="title(point)"
        />
      </div>
      <!-- Nobody: a short dim dash. -->
      <span
        v-else
        class="block h-0 w-2.5 border-t border-current opacity-35"
        aria-hidden="true"
      />
      <span
        v-if="gap[zone]"
        class="sr-only"
      >{{ $t(zone === 'left' ? 'spectrum.gapLeft' : 'spectrum.gapRight') }}</span>
      <span
        v-if="labels"
        class="mt-1.5 text-micro font-semibold uppercase tracking-[0.08em]"
        :class="counts[zone] ? 'opacity-70' : 'opacity-40'"
      >{{ $t(`spectrum.${zone}`) }}<template v-if="gap[zone]"> · {{ $t('spectrum.nobody') }}</template></span>
    </div>
  </div>
</template>
