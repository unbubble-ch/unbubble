<script setup lang="ts">
import { formatLean, pct, spectrumModel, zoneOf, type SpectrumPoint } from '#shared/domain/spectrum'
import { isBlindSpot } from '#shared/domain/flags'
import type { OutletRead } from '~/client'

/**
 * The Spectrum: every covering newsroom as a tick at its exact fög position on
 * one axis. unbubble's signature component (design study 2026-08-28, form
 * chosen by the owner on the same day after a comparison of four).
 *
 * A rug plot, deliberately: one thin tick per newsroom, no bins, no stacks,
 * no counts. It replaces the three-segment L/C/R percentage bar, and the
 * difference is not cosmetic. A bar shows shares of a bucket; this shows
 * *positions*: where each newsroom sits, how far apart two of them are, and
 * -- the point of the product -- that a whole side of the axis is empty.
 * Position is encoded by place, never by hue: every hue is a Swiss party's,
 * and a coloured bar is Ground News. Where ticks stand close they darken into
 * a cluster, which is the honest reading of "several newsrooms near the
 * centre" without pretending to count them.
 *
 * Three kinds of knowledge, three marks. A measured title is a solid tick at
 * its value. A title unbubble only *classified* is hollow, and it sits on the
 * one number the classification asserts: a chevron at the ±15 cut pointing
 * outward for left and right ("somewhere beyond this line"), a circle at zero
 * for centre. No position is invented -- the mark stands on the cut, and its
 * shape says how much is unknown. A title with no rating at all is off the axis
 * in a tray, shown at the large size only; on a card that count is in the hover.
 *
 * The axis is drawn in three parts -- a grey band for the centre zone between
 * two crisp ink lines for the poles, ink verticals at the ±15 cut -- and each
 * tick takes the tone of its zone: grey inside the centre band, ink on the
 * poles. A reader sees "one voice outside the centre" before reading a digit.
 *
 * Beneath the axis, one digit per zone: how many newsrooms the site's ±15 cut
 * puts left, centre and right. The ticks give the positions, the digits give
 * the three-way count, and the two never disagree because both come from the
 * same rule.
 *
 * The empty side is drawn as a dotted axis only when `ratings.is_blind_spot`
 * said so on the server (the `for_the_left` / `for_the_right` coverage flags).
 * A story only the centre carried leaves both sides empty and neither dotted:
 * an absence is a claim only when the other side is present (docs/product.md 8.2b).
 * The same fact always exists as text -- `sr-only` here, a kicker, a section
 * head or «Was fehlt» beside it -- so the line is never the sole carrier.
 */
const props = defineProps<{
  outlets?: readonly OutletRead[] | null
  /** `Coverage.flags` -- `for_the_left` / `for_the_right` place the marker. */
  flags?: readonly string[] | null
  size?: 'sm' | 'md' | 'lg'
  /** Axis captions (links · Mitte · rechts) beneath the track. */
  labels?: boolean
  /** Tracked titles that did *not* cover the story, drawn faint for context
      (the outlet page shows one title among all fifteen). */
  ghosts?: readonly OutletRead[] | null
  /** Newsroom id to emphasise, on the outlet page. */
  highlight?: string | null
  /** Show the unmeasured tray. Defaults to the large size only. */
  tray?: boolean
}>()

const { t } = useI18n()

const model = computed(() => spectrumModel(props.outlets))
const ghostModel = computed(() => (props.ghosts?.length ? spectrumModel(props.ghosts) : null))

const size = computed(() => props.size ?? 'md')
/**
 * The axis sits above the vertical middle so that the three counts fit beneath
 * it: ticks stand on the line, numbers hang under it.
 */
const dims = computed(() => ({
  sm: { height: 30, tick: 10, hit: 8, axis: 11, digit: 10, band: 5, chevron: 6 },
  md: { height: 42, tick: 14, hit: 10, axis: 15, digit: 11.5, band: 6, chevron: 8 },
  lg: { height: 58, tick: 20, hit: 12, axis: 20, digit: 13, band: 8, chevron: 10 }
}[size.value]))

const bandStart = computed(() => pct(model.value.leftMax))
const bandEnd = computed(() => pct(model.value.rightMin))

const gapLeft = computed(() => isBlindSpot(props.flags, 'left'))
const gapRight = computed(() => isBlindSpot(props.flags, 'right'))
const showTray = computed(() => props.tray ?? size.value === 'lg')

/** Every measured newsroom, flat, in axis order. */
const measured = computed(() => model.value.bins.flatMap(bin => bin.points))

/**
 * How many newsrooms the site's own cut puts on each side. Measured titles by
 * value against ±15, classified-only titles by their side; unmeasured titles
 * count nowhere here (they are in the tray or the hover). This is the same rule
 * `SourceGroups` groups the articles by, so the numbers under the axis and the
 * group heads on the story page can never disagree.
 */
const counts = computed(() => {
  const m = model.value
  const by = (zone: 'left' | 'centre' | 'right') => measured.value.filter(p => zoneOf(p, model.value) === zone).length
  return {
    left: by('left') + m.editorial.left.length,
    centre: by('centre') + m.editorial.centre.length,
    right: by('right') + m.editorial.right.length
  }
})
const zoneMid = computed(() => ({
  left: bandStart.value / 2,
  centre: (bandStart.value + bandEnd.value) / 2,
  right: bandEnd.value + (100 - bandEnd.value) / 2
}))
const ghostMeasured = computed(() =>
  (ghostModel.value?.bins ?? []).flatMap(bin => bin.points).filter(p => p.key !== props.highlight)
)

function title(point: SpectrumPoint): string {
  if (point.value != null) return `${point.name} · ${formatLean(point.value)}`
  if (point.side) {
    const side = t(`coverage.${point.side}`)
    return `${point.name} · ${side} · ${t('spectrum.editorial')}`
  }
  return `${point.name} · ${t('spectrum.unmeasured')}`
}

/**
 * The axis in one sentence. `role="img"` makes it a leaf of the accessibility
 * tree, so the captions drawn inside it are never read out: the empty side,
 * which is the claim the dotted line makes visually, belongs in the label.
 */
const aria = computed(() => {
  const head = t('spectrum.aria', { measured: model.value.measuredCount, unmeasured: model.value.unmeasured.length })
  const gaps: string[] = []
  if (gapLeft.value) gaps.push(t('spectrum.gapLeft'))
  if (gapRight.value) gaps.push(t('spectrum.gapRight'))
  return [head, ...gaps].join(' · ')
})

const unmeasuredNames = computed(() => model.value.unmeasured.map(p => p.name).join(', '))

/** The whole axis's hover: the tray is off the card, so its content is here. */
const axisTitle = computed(() =>
  !showTray.value && model.value.unmeasured.length
    ? `${t('spectrum.unmeasured')}: ${unmeasuredNames.value}`
    : undefined
)
</script>

<template>
  <div
    class="flex items-center gap-3"
    role="img"
    :aria-label="aria"
  >
    <div
      class="relative min-w-0 flex-1"
      :style="{ height: `${dims.height}px` }"
      :title="axisTitle"
    >
      <!-- The centre band, where the site's own cut puts «Mitte». -->
      <div
        class="absolute -translate-y-1/2 bg-ink-200"
        :style="{ top: `${dims.axis}px`, left: `${bandStart}%`, width: `${bandEnd - bandStart}%`, height: `${dims.band}px` }"
        aria-hidden="true"
      />
      <!-- The axis and zero. -->
      <div
        class="absolute inset-x-0 h-px bg-ink-950"
        :style="{ top: `${dims.axis}px` }"
        aria-hidden="true"
      />
      <div
        class="absolute left-1/2 w-px -translate-x-1/2 -translate-y-1/2 bg-ink-400"
        :style="{ top: `${dims.axis}px`, height: `${Math.round(dims.tick * 0.5)}px` }"
        aria-hidden="true"
      />
      <!-- The three zones, made explicit: a thin vertical at each cut. -->
      <div
        v-for="edge in [bandStart, bandEnd]"
        :key="edge"
        class="absolute w-px -translate-x-1/2 -translate-y-1/2 bg-ink-950"
        :style="{ left: `${edge}%`, top: `${dims.axis}px`, height: `${dims.tick + 8}px` }"
        aria-hidden="true"
      />

      <!-- A side nobody reported from, when the server says that absence is a
           claim: the axis itself turns dotted there. Absence is drawn as the
           line breaking up, not as a highlight over empty space -- a yellow
           bar over nothing asked the reader to look at nothing. The statement
           lives in text beside it (kicker, section head, «Was fehlt»). -->
      <span
        v-if="gapLeft"
        class="absolute h-[3px] -translate-y-1/2 bg-paper"
        :style="{ top: `${dims.axis}px`, left: 0, width: `${bandStart}%` }"
        :title="$t('spectrum.gapLeft')"
      ><i
        class="block h-0 border-t-2 border-dotted border-ink-400"
        style="margin-top: 1px"
        aria-hidden="true"
      /><span class="sr-only">{{ $t('spectrum.gapLeft') }}</span></span>
      <span
        v-if="gapRight"
        class="absolute h-[3px] -translate-y-1/2 bg-paper"
        :style="{ top: `${dims.axis}px`, left: `${bandEnd}%`, right: 0 }"
        :title="$t('spectrum.gapRight')"
      ><i
        class="block h-0 border-t-2 border-dotted border-ink-400"
        style="margin-top: 1px"
        aria-hidden="true"
      /><span class="sr-only">{{ $t('spectrum.gapRight') }}</span></span>

      <!-- Context: the tracked titles that did not cover this, faint and behind. -->
      <span
        v-for="point in ghostMeasured"
        :key="`ghost-${point.key}`"
        class="absolute flex -translate-x-1/2 -translate-y-1/2 items-center justify-center"
        :style="{ top: `${dims.axis}px`, left: `${pct(point.value ?? 0)}%`, width: `${dims.hit}px`, height: `${dims.tick}px` }"
        :title="title(point)"
      ><i
        class="block h-full w-[2px] bg-hairline"
        aria-hidden="true"
      /></span>

      <!-- Measured newsrooms: one tick each, exactly where the study put them.
           The tick is 2 px; the element around it is wider, for the hover. -->
      <span
        v-for="point in measured"
        :key="point.key"
        class="absolute flex -translate-x-1/2 -translate-y-1/2 items-center justify-center"
        :style="{ top: `${dims.axis}px`, left: `${pct(point.value ?? 0)}%`, width: `${dims.hit}px`, height: `${highlight && point.key === highlight ? dims.tick * 1.4 : dims.tick}px` }"
        :title="title(point)"
      ><i
        class="block h-full"
        :class="[
          zoneOf(point, model) === 'centre' ? 'bg-ink-500' : 'bg-ink-950',
          highlight && point.key === highlight ? 'w-[3px] outline outline-2 outline-paper' : 'w-[2px]'
        ]"
        aria-hidden="true"
      /></span>

      <!-- The count per zone, beneath the axis: the fact the site's own cut
           produces, readable without counting ticks. Titles unbubble only
           classified to a side (no fög value) stand as short muted ticks right
           beside their side's digit, so it is visible that they are counted
           there -- and visibly not measured. -->
      <div
        v-for="zone in (['left', 'centre', 'right'] as const)"
        :key="zone"
        class="absolute flex -translate-x-1/2 items-center gap-[3px] leading-none tabular-nums"
        :style="{ left: `${zoneMid[zone]}%`, top: `${dims.axis + dims.tick / 2 + 4}px`, fontSize: `${dims.digit}px` }"
        :title="`${$t(`coverage.${zone}`)}: ${$t('story.newsroomCount', { n: counts[zone] }, counts[zone])}`"
      >
        <span
          class="font-semibold"
          :class="!counts[zone] ? 'text-dimmed' : zone === 'centre' ? 'text-muted' : 'text-default'"
        >{{ counts[zone] }}</span>
      </div>

      <!-- Classified, not measured: hollow marks on the one number the
           classification asserts. Chevrons at the cut point outward -- «left
           of here, how far unknown» -- and stack outward when several titles
           share a side; centre classifications are circles at zero. -->
      <div
        v-for="side in (['left', 'right'] as const)"
        :key="`cls-${side}`"
        class="absolute flex -translate-y-1/2 items-center px-[3px]"
        :class="side === 'left' ? 'flex-row-reverse -translate-x-full' : ''"
        :style="{ top: `${dims.axis}px`, left: `${side === 'left' ? bandStart : bandEnd}%`, gap: `${Math.max(1, Math.round(dims.chevron * 0.4))}px` }"
      >
        <span
          v-for="point in model.editorial[side]"
          :key="point.key"
          class="block rotate-45 border-ink-950 bg-paper"
          :class="[
            side === 'left' ? 'border-b border-l' : 'border-r border-t',
            highlight && point.key === highlight ? 'border-[2px]' : ''
          ]"
          :style="{ width: `${dims.chevron}px`, height: `${dims.chevron}px` }"
          :title="title(point)"
        />
      </div>
      <div
        v-if="model.editorial.centre.length"
        class="absolute left-1/2 flex -translate-x-1/2 -translate-y-1/2 items-center gap-[2px]"
        :style="{ top: `${dims.axis}px` }"
      >
        <span
          v-for="point in model.editorial.centre"
          :key="point.key"
          class="block rounded-full border border-ink-950 bg-paper"
          :class="highlight && point.key === highlight ? 'border-[2px]' : ''"
          :style="{ width: `${dims.chevron}px`, height: `${dims.chevron}px` }"
          :title="title(point)"
        />
      </div>

      <div
        v-if="labels"
        class="absolute top-full mt-0.5 flex w-full justify-between text-micro font-semibold uppercase tracking-[0.08em] text-muted"
        aria-hidden="true"
      >
        <span>{{ $t('spectrum.left') }}<template v-if="gapLeft"> · {{ $t('spectrum.nobody') }}</template></span>
        <span>{{ $t('spectrum.centre') }}</span>
        <span><template v-if="gapRight">{{ $t('spectrum.nobody') }} · </template>{{ $t('spectrum.right') }}</span>
      </div>
    </div>

    <!-- Off the axis, on the page: the titles the study never measured. -->
    <div
      v-if="showTray && model.unmeasured.length"
      class="flex shrink-0 items-center gap-1 text-micro text-muted"
      :title="`${$t('spectrum.unmeasured')}: ${unmeasuredNames}`"
    >
      <i
        v-for="point in model.unmeasured"
        :key="point.key"
        class="block size-[8px] border border-ink-950"
      />
      <span>{{ $t('spectrum.unmeasured') }}</span>
    </div>
  </div>
</template>
