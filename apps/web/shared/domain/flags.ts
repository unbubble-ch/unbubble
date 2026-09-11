/**
 * Whether one side's silence on a story is something unbubble is willing to
 * say out loud.
 *
 * The API emits two families of coverage flag and they mean different things.
 * `left_absent` / `right_absent` are arithmetic: nobody on that side filed.
 * `for_the_left` / `for_the_right` are the product's claim, and they carry the
 * centre rule with them -- the other side has to be at least as present as the
 * centre before an absence is worth a heading (docs/product.md 8.2b). Without that
 * rule 41 published stories ran "von links nicht berichtet" over a byline list
 * naming Blick, Tages-Anzeiger and Le Temps, and a story only the centre
 * carried satisfied "the left is not covering this" and "the right is not
 * covering this" at the same time.
 *
 * So only the strict flags count as a gap, everywhere -- the axis, the source
 * list, the story page's «Was fehlt», the card badge and the social card. Five
 * call sites, three of which read the loose flags too and drew markers the
 * server would not stand behind.
 */
export type BlindSpotSide = 'left' | 'right'

export const BLIND_SPOT_SIDES: readonly BlindSpotSide[] = ['left', 'right']

export function isBlindSpot(
  flags: readonly string[] | null | undefined,
  side: BlindSpotSide
): boolean {
  return (flags ?? []).includes(`for_the_${side}`)
}

/** The sides a story is a blind spot for, in axis order. */
export function blindSpotSides(flags: readonly string[] | null | undefined): BlindSpotSide[] {
  return BLIND_SPOT_SIDES.filter(side => isBlindSpot(flags, side))
}
