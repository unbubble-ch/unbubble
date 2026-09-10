import type { OutletRead, RatingRead } from '~/client'

/**
 * The model behind the Spectrum: who covered a story, and where each of them
 * sits on the fög axis.
 *
 * One point per *newsroom*, never per masthead or article: Blick and Blick
 * Romandie are one desk and one voice, exactly as the story gate counts them
 * (CLAUDE.md 3.3). Points are then sorted into three kinds, because the three
 * kinds of knowledge we have about a title are different claims and must not
 * be drawn the same way (CLAUDE.md 1.3):
 *
 * - **measured** — fög published a number. Drawn as a solid square in a bin.
 * - **classified** — unbubble assigned a side with no number
 *   (`unbubble_editorial`). Drawn hollow, *at the cut* for left and right (a
 *   chevron pointing outward: "somewhere beyond this line") and at zero for
 *   centre. The classification asserts exactly one number -- which side of the
 *   ±15 cut -- and the mark sits on that number and nowhere else, so nothing is
 *   invented and the shape says how much is unknown.
 * - **unmeasured** — no rating of any kind. Off the axis in a tray.
 *
 * Bins are 10 points wide with their edges pinned to the site's own cut
 * (`lean_left_max`, `lean_right_min`, served by the API), so no bin can straddle
 * a band boundary: Blick −12, Tages-Anzeiger −8 and Le Temps −6 stack in one
 * column that lies entirely inside the centre, NZZ +20 stands alone in the first
 * bin right of it. Decision of 2026-08-28 against loose dots: same honesty,
 * more order.
 */

export type LeanSide = 'left' | 'centre' | 'right'

export interface SpectrumPoint {
  /** Newsroom id -- the unit of counting. */
  key: string
  name: string
  value: number | null
  side: LeanSide | null
  measured: boolean
}

export interface SpectrumBin {
  /** Lower edge of the bin on the −100…+100 scale. */
  edge: number
  /** Left offset along the axis, in percent. */
  left: number
  points: SpectrumPoint[]
}

export interface SpectrumModel {
  bins: SpectrumBin[]
  editorial: { left: SpectrumPoint[], centre: SpectrumPoint[], right: SpectrumPoint[] }
  unmeasured: SpectrumPoint[]
  measuredCount: number
  leftMax: number
  rightMin: number
}

const BIN_WIDTH = 10

/** Percent along the axis for a value on −100…+100, clamped to the track. */
export function pct(value: number): number {
  return Math.min(100, Math.max(0, ((value + 100) / 200) * 100))
}

export function leanRating(outlet: OutletRead): RatingRead | undefined {
  return outlet.ratings?.find(r => r.dimension === 'left_right')
}

/** The lower edge of the bin a value falls in, edges aligned to `leftMax`. */
function binEdge(value: number, leftMax: number): number {
  const edge = Math.floor((value - leftMax) / BIN_WIDTH) * BIN_WIDTH + leftMax
  return Math.min(100 - BIN_WIDTH, Math.max(-100, edge))
}

export function spectrumModel(outlets: readonly OutletRead[] | undefined | null): SpectrumModel {
  const list = outlets ?? []
  const leftMax = list[0]?.lean_left_max ?? -15
  const rightMin = list[0]?.lean_right_min ?? 15

  // One point per newsroom. Where a desk publishes under several mastheads,
  // the *measured* one speaks for it: Blick (fög −12) and Blick Romandie (our
  // own centre classification, no number) are one newsroom, and the study's
  // figure is the better knowledge we have about that desk. Taking whichever
  // masthead the API happened to list first dropped the −12 into the
  // "unmeasured" tray.
  const byNewsroom = new Map<string, OutletRead[]>()
  for (const outlet of list) {
    const key = outlet.newsroom?.id ?? outlet.id
    const group = byNewsroom.get(key) ?? []
    group.push(outlet)
    byNewsroom.set(key, group)
  }
  const rank = (outlet: OutletRead) => {
    const rating = leanRating(outlet)
    if (rating?.value != null) return 2
    if (rating?.side || outlet.lean) return 1
    return 0
  }
  const points: SpectrumPoint[] = []
  for (const [key, group] of byNewsroom) {
    const outlet = [...group].sort((a, b) => rank(b) - rank(a))[0]!
    const rating = leanRating(outlet)
    const value = rating?.value ?? null
    points.push({
      key,
      name: outlet.name,
      value,
      side: (rating?.side ?? outlet.lean ?? null) as LeanSide | null,
      measured: value != null
    })
  }

  const byEdge = new Map<number, SpectrumPoint[]>()
  const editorial = { left: [] as SpectrumPoint[], centre: [] as SpectrumPoint[], right: [] as SpectrumPoint[] }
  const unmeasured: SpectrumPoint[] = []

  for (const point of points) {
    if (point.measured && point.value != null) {
      const edge = binEdge(point.value, leftMax)
      const bucket = byEdge.get(edge) ?? []
      bucket.push(point)
      byEdge.set(edge, bucket)
    } else if (point.side === 'left' || point.side === 'right' || point.side === 'centre') {
      editorial[point.side].push(point)
    } else {
      unmeasured.push(point)
    }
  }

  const bins = [...byEdge.entries()]
    .sort(([a], [b]) => a - b)
    .map(([edge, pts]) => ({
      edge,
      left: pct(edge),
      // Most extreme first within a bin, so the column reads outward from the axis.
      points: pts.sort((a, b) => Math.abs(b.value ?? 0) - Math.abs(a.value ?? 0))
    }))

  return {
    bins,
    editorial,
    unmeasured,
    measuredCount: points.filter(p => p.measured).length,
    leftMax,
    rightMin
  }
}

/** "+20", "−12", "0" -- the sign is the direction, and dropping it loses the point. */
export function formatLean(value: number): string {
  const rounded = Math.round(value)
  if (rounded > 0) return `+${rounded}`
  if (rounded < 0) return `−${Math.abs(rounded)}`
  return '0'
}

/**
 * How many newsrooms the tally draws for these outlets: one per newsroom id,
 * mastheads of one desk collapsed. The tile prints this number beside the
 * dots so the two can never disagree. It differs from the story's gate count
 * (`newsroom_count`) when a newsroom is present through a commentary rather
 * than a report -- the dot is drawn, so it is counted here.
 */
export function talliedNewsrooms(outlets: readonly OutletRead[] | undefined | null): number {
  return new Set((outlets ?? []).map(o => o.newsroom?.id ?? o.id)).size
}

/** The side of the cut a point falls on, as the tally draws it. */
export function zoneOf(point: SpectrumPoint, model: SpectrumModel): LeanSide {
  if (point.value != null) {
    if (point.value <= model.leftMax) return 'left'
    if (point.value >= model.rightMin) return 'right'
    return 'centre'
  }
  return point.side ?? 'centre'
}

/**
 * A fourth answer the spectrum itself does not need: no rating at all.
 *
 * `zoneOf` places a point that is already on the axis, so "unmeasured" cannot
 * arise there. Every list *beside* the instrument needs it, because an outlet
 * no study measured is a gap in our data rather than a centrist -- and sorting
 * or labelling it as centre would be the unsourced judgement CLAUDE.md 1.3
 * forbids.
 */
export type OutletZone = LeanSide | 'unmeasured'

/**
 * Which of the three kinds of knowledge we have about an outlet, and where it
 * puts it: measured against the served cut, classified by us without a number,
 * or not rated at all.
 *
 * One function because this was written out four times -- the outlet index, the
 * story source list, the per-source card and the spectrum's own tray -- and
 * `SourceGroups`' own note says the list and the instrument above it must not
 * disagree. Deriving the same boundary independently is exactly the drift that
 * put a "Mitte" badge inside an axis shaded as "links".
 *
 * The thresholds come off the outlet, never a local default: the server owns
 * where the cut sits (CLAUDE.md 8.2b) and the fallbacks here only cover a
 * response that predates those fields.
 *
 * `outlet.lean` is a last resort and provably redundant -- the API derives it
 * from this same rating row (`ratings.bucket_of` returns null when there is no
 * left-right row), so it cannot contradict the branches above it.
 */
export function outletZone(outlet: OutletRead): OutletZone {
  const rating = leanRating(outlet)
  if (rating?.value != null) {
    if (rating.value <= (outlet.lean_left_max ?? -15)) return 'left'
    if (rating.value >= (outlet.lean_right_min ?? 15)) return 'right'
    return 'centre'
  }
  const side = rating?.side ?? outlet.lean
  return side === 'left' || side === 'centre' || side === 'right' ? side : 'unmeasured'
}
