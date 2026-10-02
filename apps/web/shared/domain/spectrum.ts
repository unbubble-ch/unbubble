import type { CardOutlet, RatingRead } from '~/client'

/**
 * Typed against `CardOutlet`, the smallest outlet shape the API serves. The
 * story page's `OutletRead` carries every one of its fields, so both shapes go
 * through the same rule: the front page's cards and the story page draw the
 * tally from one function, not from two copies that could disagree.
 */

/**
 * The model behind the Spectrum: who covered a story, and where each of them
 * sits on the fög axis.
 *
 * One point per *newsroom*, never per masthead or article: Blick and Blick
 * Romandie are one desk and one voice, exactly as the story gate counts them
 * (docs/sources.md 3.3). Points are then sorted into three kinds, because the three
 * kinds of knowledge we have about a title are different claims and must stay
 * apart wherever a reader meets one (docs/product.md 1.3). How they are told
 * apart is the instrument's business: on the Spectrum, whose subject is the
 * position itself, the mark says it; on the tally, whose subject is who
 * reported, the words do (see `LeanDots`).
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
 *
 * This lives in `shared/` because the cut is the backend's rule and the browser,
 * Nitro's Markdown renderings and the social cards must all apply it the same
 * way. Deriving the same boundary independently is what put a "Mitte" badge
 * inside an axis shaded as "links"; it also produced two different words for
 * the same unrated outlet in two Markdown renderers.
 */

export type LeanSide = 'left' | 'centre' | 'right'

/**
 * A fourth answer the axis itself does not need: no rating at all.
 *
 * Every list *beside* the instrument needs it, because an outlet no study
 * measured is a gap in our data rather than a centrist -- and sorting or
 * labelling it as centre would be the unsourced judgement docs/product.md 1.3
 * forbids. One word for it, `unmeasured`, matching `spectrum.unmeasured` in the
 * locale files.
 */
export type OutletZone = LeanSide | 'unmeasured'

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

/**
 * Where the cut sits when there is no outlet to read it from.
 *
 * The API serves `lean_left_max` and `lean_right_min` on every outlet and both
 * are required, so a populated model always takes the server's values. Only an
 * empty spectrum reaches these -- a band drawn with nothing on it -- and it
 * still needs two numbers to place the band's edges.
 */
const EMPTY_SPECTRUM_CUT = { leftMax: -15, rightMin: 15 }

/** Percent along the axis for a value on −100…+100, clamped to the track. */
export function pct(value: number): number {
  return Math.min(100, Math.max(0, ((value + 100) / 200) * 100))
}

export function leanRating(outlet: CardOutlet): RatingRead | undefined {
  return outlet.ratings?.find(r => r.dimension === 'left_right')
}

/**
 * The one rule: which side of the site's own cut a measured value falls on.
 *
 * Inclusive at both edges, so a title sitting exactly on the cut counts as the
 * pole rather than the centre -- the cut is where the study's scale stops being
 * ambiguous, not where it becomes so.
 */
export function sideOfValue(value: number, leftMax: number, rightMin: number): LeanSide {
  if (value <= leftMax) return 'left'
  if (value >= rightMin) return 'right'
  return 'centre'
}

/** The lower edge of the bin a value falls in, edges aligned to `leftMax`. */
function binEdge(value: number, leftMax: number): number {
  const edge = Math.floor((value - leftMax) / BIN_WIDTH) * BIN_WIDTH + leftMax
  return Math.min(100 - BIN_WIDTH, Math.max(-100, edge))
}

export function spectrumModel(outlets: readonly CardOutlet[] | undefined | null): SpectrumModel {
  const list = outlets ?? []
  const leftMax = list[0]?.lean_left_max ?? EMPTY_SPECTRUM_CUT.leftMax
  const rightMin = list[0]?.lean_right_min ?? EMPTY_SPECTRUM_CUT.rightMin

  // One point per newsroom. Where a desk publishes under several mastheads,
  // the *measured* one speaks for it: Blick (fög −12) and Blick Romandie (our
  // own centre classification, no number) are one newsroom, and the study's
  // figure is the better knowledge we have about that desk. Taking whichever
  // masthead the API happened to list first dropped the −12 into the
  // "unmeasured" tray.
  const byNewsroom = new Map<string, CardOutlet[]>()
  for (const outlet of list) {
    const key = outlet.newsroom?.id ?? outlet.id
    const group = byNewsroom.get(key) ?? []
    group.push(outlet)
    byNewsroom.set(key, group)
  }
  const rank = (outlet: CardOutlet) => {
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
      points: pts.toSorted((a, b) => Math.abs(b.value ?? 0) - Math.abs(a.value ?? 0))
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
export function talliedNewsrooms(outlets: readonly CardOutlet[] | undefined | null): number {
  return new Set((outlets ?? []).map(o => o.newsroom?.id ?? o.id)).size
}

/** The side of the cut a point falls on, as the tally draws it. */
export function zoneOf(point: SpectrumPoint, model: SpectrumModel): LeanSide {
  if (point.value != null) return sideOfValue(point.value, model.leftMax, model.rightMin)
  return point.side ?? 'centre'
}

/**
 * Which of the three kinds of knowledge we have about an outlet, and where it
 * puts it: measured against the served cut, classified by us without a number,
 * or not rated at all.
 *
 * The thresholds come off the outlet and only off the outlet: the server owns
 * where the cut sits (docs/product.md 8.2b) and both fields are required on
 * both outlet shapes, so a local default could only ever mask a response that is
 * already wrong.
 *
 * `outlet.lean` is a last resort and provably redundant -- the API derives it
 * from this same rating row (`ratings.bucket_of` returns null when there is no
 * left-right row), so it cannot contradict the branches above it.
 */
export function outletZone(outlet: CardOutlet): OutletZone {
  const rating = leanRating(outlet)
  if (rating?.value != null) {
    return sideOfValue(rating.value, outlet.lean_left_max, outlet.lean_right_min)
  }
  const side = rating?.side ?? outlet.lean
  return side === 'left' || side === 'centre' || side === 'right' ? side : 'unmeasured'
}
