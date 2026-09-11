import type { RatingRead } from '~/client'

/**
 * The top of each study's own scale.
 *
 * Two studies back the quality score and they do not share a range. MQR
 * publishes 0-100 and covers nine of the outlets including both broadcasters;
 * the fög Jahrbuch publishes 0-10 and is used only for Corriere del Ticino,
 * which MQR has no row for. docs/sources.md 3.2 forbids blending them into one
 * number -- different methodologies, and no citation could carry the result --
 * so nothing here invents a combined score. This is display normalisation
 * only: it puts two rankings on one axis so a list can be ordered and a
 * threshold can mean something, while every rendered number stays the study's
 * own value against the study's own scale.
 *
 * Measured, and this is what licenses the shared axis: over the 22 brands both
 * studies rate, Spearman rank r = 0.93. Same ordering, different level.
 *
 * The client knows this map because the API does not serve it: a rating comes
 * with its `scale` name and its raw value, which is the honest payload -- the
 * scale's ceiling is a fact about the published study, not about the rating
 * row, and inventing a `max` field on every row would repeat it thousands of
 * times. Adding a study therefore means one line here.
 */
const SCALE_MAX: Record<string, number> = {
  mqr_0_100: 100,
  foeg_qualitaetsscore_0_10: 10
}

/**
 * A quality rating as a 0-1 share of its own scale, or null when unrated.
 *
 * Null is not zero and callers must keep the distinction: a missing score is an
 * absence in our data, not a low mark. Ranking SRF last on a number nobody
 * published about it would be the unsourced judgement this product refuses to
 * make (docs/product.md 1.3).
 *
 * This lived twice, and the copies disagreed. `QualityStars` normalised by
 * scale; the story page's quality sort compared raw values, so Corriere del
 * Ticino's 5.5 was ranked against Blick's 50 and always sorted last among the
 * rated outlets -- when 5.5 of 10 is 55%, above Blick and below Watson. One
 * function, used by the stars, the sort and the filter alike.
 */
export function qualityShare(rating?: RatingRead | null): number | null {
  if (rating?.value == null) return null
  const max = SCALE_MAX[rating.scale] ?? 10
  return Math.min(1, Math.max(0, rating.value / max))
}

/** The quality rating on an outlet, if a study measured this title. */
export function qualityRating(
  ratings?: readonly RatingRead[] | null
): RatingRead | undefined {
  return ratings?.find(r => r.dimension === 'quality')
}

/**
 * The top of the scale a rating was measured on -- for the label, which must
 * always read as the study's own number against the study's own range ("71/100",
 * "5,5/10"). The normalised share is for ordering; this is for telling the
 * truth about where the number came from.
 */
export function scaleMax(rating?: RatingRead | null): number {
  return SCALE_MAX[rating?.scale ?? ''] ?? 10
}
