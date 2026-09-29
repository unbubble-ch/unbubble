import { describe, expect, it } from 'vitest'
import { rowNeedsPlaceholder } from '#shared/domain/story'
import type { StorySummary } from '~/client'

function story(hasImage: boolean): StorySummary {
  return {
    preview_image: hasImage
      ? { url: 'https://img.example/p.jpg', credit: 'KEYSTONE', outlet_name: 'SRF News', outlet_slug: 'srf-news', article_url: 'https://srf.ch/a' }
      : null
  } as StorySummary
}

describe('rowNeedsPlaceholder', () => {
  it('holds the frame when only one tile in a pair has a picture', () => {
    // One photograph beside one empty column reads as a fault; the wordmark is
    // the lesser flaw, and hiding the real picture would spend a publisher's
    // asset to tidy a layout.
    expect(rowNeedsPlaceholder([story(true), story(false)])).toBe(true)
    expect(rowNeedsPlaceholder([story(false), story(true)])).toBe(true)
  })

  it('leaves a pair alone when both have a picture', () => {
    expect(rowNeedsPlaceholder([story(true), story(true)])).toBe(false)
  })

  it('leaves a pair alone when neither has one', () => {
    // Two empty columns are a text row, which is a shape the page already has.
    expect(rowNeedsPlaceholder([story(false), story(false)])).toBe(false)
  })

  it('never gives a lone tile a frame', () => {
    // Nothing to match, so the wordmark would print where nothing was missing.
    expect(rowNeedsPlaceholder([story(false)])).toBe(false)
    expect(rowNeedsPlaceholder([story(true)])).toBe(false)
  })
})
