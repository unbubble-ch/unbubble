import { describe, expect, it } from 'vitest'
import { deskCard, piecesRead, resolveHomePage, rowNeedsPlaceholder } from '#shared/domain/story'
import type { CardOutlet, StoryCard } from '~/client'

function story(hasImage: boolean): StoryCard {
  return {
    preview_image: hasImage
      ? { url: 'https://img.example/p.jpg', credit: 'KEYSTONE', outlet_name: 'SRF News', outlet_slug: 'srf-news', article_url: 'https://srf.ch/a' }
      : null
  } as StoryCard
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

function card(slug: string, outletSlugs: string[]): StoryCard {
  return { id: slug, slug, title: slug, article_count: 1, newsroom_count: 1, outlet_slugs: outletSlugs } as StoryCard
}

function cardOutlet(slug: string): CardOutlet {
  return {
    id: `id-${slug}`,
    name: slug.toUpperCase(),
    slug,
    language: 'de',
    newsroom: { id: `desk-${slug}` },
    lean_left_max: -15,
    lean_right_min: 15
  }
}

describe('resolveHomePage', () => {
  it('gives every card its outlets, in the order the API listed them', () => {
    const page = resolveHomePage({
      lead: card('lead', ['nzz', 'blick']),
      sections: [{ key: 'top', stories: [card('a', ['blick', 'rts-info'])] }],
      outlets: [cardOutlet('nzz'), cardOutlet('blick'), cardOutlet('rts-info')]
    })

    expect(page.lead?.outlets.map(o => o.slug)).toEqual(['nzz', 'blick'])
    expect(page.sections[0]!.stories[0]!.outlets.map(o => o.slug)).toEqual(['blick', 'rts-info'])
    // One object per outlet, shared by the cards that name it.
    expect(page.lead?.outlets[1]).toBe(page.sections[0]!.stories[0]!.outlets[0])
  })

  it('draws no dot for an outlet the page did not serve rather than guessing one', () => {
    const page = resolveHomePage({ lead: card('lead', ['nzz', 'unknown']), outlets: [cardOutlet('nzz')] })
    expect(page.lead?.outlets.map(o => o.slug)).toEqual(['nzz'])
  })

  it('keeps an empty page empty', () => {
    expect(resolveHomePage({})).toMatchObject({ lead: null, sections: [] })
  })
})

describe('deskCard', () => {
  const report = { is_commentary: false, pieces_read: 1, text: 'reports' }
  const commentary = { is_commentary: true, pieces_read: 1, text: 'commentary' }

  it('shows one reading per block, the reports\' on a release that has both', () => {
    // Releases from before one card read all of a newsroom's pieces carry one
    // card per kind; two stacked readings read as two verdicts.
    expect(deskCard([commentary, report])?.text).toBe('reports')
  })

  it('falls back to the commentary\'s card when that is all the newsroom has', () => {
    expect(deskCard([commentary])?.text).toBe('commentary')
  })

  it('shows nothing rather than inventing a reading', () => {
    expect(deskCard([])).toBeUndefined()
  })
})

describe('piecesRead', () => {
  it('states what the card read, never what the page lists', () => {
    expect(piecesRead({ is_commentary: false, pieces_read: 4 })).toBe(4)
  })

  it('says nothing for a single piece or a card stored before the count', () => {
    expect(piecesRead({ is_commentary: false, pieces_read: 1 })).toBeNull()
    expect(piecesRead({ is_commentary: false })).toBeNull()
    expect(piecesRead(undefined)).toBeNull()
  })
})
