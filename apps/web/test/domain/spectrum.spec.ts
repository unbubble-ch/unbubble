import { describe, expect, it } from 'vitest'
import type { OutletRead, RatingRead } from '../../app/client'
import { outletZone, sideOfValue, spectrumModel, zoneOf } from '../../shared/domain/spectrum'

/**
 * The cut is the one number this product asserts in its own voice, and it is
 * served rather than assumed. These cases are the edges the four separate
 * implementations disagreed on: what happens exactly on the line, and what an
 * outlet no study measured is called.
 */

function rating(partial: Partial<RatingRead>): RatingRead {
  return { dimension: 'left_right', scale: 'foeg_-100_100', value: null, ...partial } as RatingRead
}

function outlet(partial: Partial<OutletRead> & { id: string }): OutletRead {
  return {
    name: partial.id,
    slug: partial.id,
    language: 'de',
    lean_left_max: -15,
    lean_right_min: 15,
    newsroom: { id: `newsroom-${partial.id}` },
    ratings: [],
    ...partial
  } as unknown as OutletRead
}

describe('sideOfValue', () => {
  it('puts a value on the cut with the pole, not the centre', () => {
    expect(sideOfValue(-15, -15, 15)).toBe('left')
    expect(sideOfValue(15, -15, 15)).toBe('right')
  })

  it('puts the values just inside the cut in the centre', () => {
    expect(sideOfValue(-14.9, -15, 15)).toBe('centre')
    expect(sideOfValue(14.9, -15, 15)).toBe('centre')
    expect(sideOfValue(0, -15, 15)).toBe('centre')
  })

  it('follows the served cut rather than a hard-coded ±15', () => {
    // Blick at −12 is centre at the site's own cut and left at a ±10 one; that
    // one bit is the whole of open item 9.
    expect(sideOfValue(-12, -15, 15)).toBe('centre')
    expect(sideOfValue(-12, -10, 10)).toBe('left')
  })
})

describe('outletZone', () => {
  it('reads the cut off the outlet, not a local default', () => {
    const blick = outlet({ id: 'blick', ratings: [rating({ value: -12 })], lean_left_max: -10, lean_right_min: 10 })
    expect(outletZone(blick)).toBe('left')
  })

  it('measures WOZ left and NZZ right at the site cut', () => {
    expect(outletZone(outlet({ id: 'woz', ratings: [rating({ value: -80 })] }))).toBe('left')
    expect(outletZone(outlet({ id: 'nzz', ratings: [rating({ value: 20 })] }))).toBe('right')
  })

  it('honours a classification that carries a side but no number', () => {
    expect(outletZone(outlet({ id: 'republik', ratings: [rating({ side: 'left', scale: 'unbubble_editorial' })] }))).toBe('left')
  })

  it('calls an outlet no study measured "unmeasured", never centre', () => {
    // RSI: fög measured no Italian-language title (docs/sources.md 3.1). Sorting or
    // labelling it as a centrist would assert something no study says.
    expect(outletZone(outlet({ id: 'rsi' }))).toBe('unmeasured')
  })
})

describe('spectrumModel', () => {
  it('draws one point per newsroom and lets the measured masthead speak for it', () => {
    const model = spectrumModel([
      outlet({ id: 'blick', ratings: [rating({ value: -12 })], newsroom: { id: 'ringier' } } as never),
      outlet({ id: 'blick-romandie', language: 'fr', lean: 'centre', newsroom: { id: 'ringier' } } as never)
    ])
    expect(model.measuredCount).toBe(1)
    expect(model.bins.flatMap(b => b.points).map(p => p.value)).toEqual([-12])
  })

  it('keeps an unrated newsroom off the axis rather than at zero', () => {
    const model = spectrumModel([outlet({ id: 'rsi', newsroom: { id: 'rsi' } } as never)])
    expect(model.bins).toHaveLength(0)
    expect(model.unmeasured.map(p => p.key)).toEqual(['rsi'])
  })

  it('takes the cut from the served outlets', () => {
    const model = spectrumModel([outlet({ id: 'x', lean_left_max: -10, lean_right_min: 10 })])
    expect([model.leftMax, model.rightMin]).toEqual([-10, 10])
  })

  it('agrees with outletZone on where a point falls', () => {
    const nzz = outlet({ id: 'nzz', ratings: [rating({ value: 20 })] })
    const model = spectrumModel([nzz])
    expect(zoneOf(model.bins[0]!.points[0]!, model)).toBe(outletZone(nzz))
  })
})
