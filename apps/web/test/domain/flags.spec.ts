import { describe, expect, it } from 'vitest'
import { blindSpotSides, isBlindSpot } from '../../shared/domain/flags'

/**
 * `left_absent` is arithmetic; `for_the_left` is the claim. Reading the first
 * as the second is what drew a gap marker on stories only the centre carried,
 * under a heading the byline list beneath it disproved (docs/product.md 8.2b).
 */
describe('isBlindSpot', () => {
  it('accepts the strict flag', () => {
    expect(isBlindSpot(['for_the_left'], 'left')).toBe(true)
    expect(isBlindSpot(['for_the_right'], 'right')).toBe(true)
  })

  it('refuses the bare-absence flag', () => {
    expect(isBlindSpot(['left_absent'], 'left')).toBe(false)
    expect(isBlindSpot(['right_absent'], 'right')).toBe(false)
  })

  it('does not let one side answer for the other', () => {
    expect(isBlindSpot(['for_the_left'], 'right')).toBe(false)
  })

  it('treats a missing flag list as no claim', () => {
    expect(isBlindSpot(undefined, 'left')).toBe(false)
    expect(isBlindSpot(null, 'right')).toBe(false)
    expect(isBlindSpot([], 'left')).toBe(false)
  })
})

describe('blindSpotSides', () => {
  it('returns the flagged sides in axis order', () => {
    expect(blindSpotSides(['for_the_right', 'for_the_left'])).toEqual(['left', 'right'])
  })

  it('returns nothing for a story only the centre carried', () => {
    expect(blindSpotSides(['left_absent', 'right_absent'])).toEqual([])
  })
})
