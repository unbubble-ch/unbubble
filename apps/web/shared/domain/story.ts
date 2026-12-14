import type { CardOutlet, HomePage, Section, StoryCard, StorySource, Subject, SubjectEntry, SynthesisRead } from '~/client'

type Article = NonNullable<StorySource['article']>

/**
 * Every article one newsroom filed on a story, in publication order: the
 * representative piece first, its follow-ups after it.
 *
 * A source is a newsroom, not an article. The shape that carries that --
 * `article` beside `more_from_newsroom` -- is right for the gate, which counts
 * desks, and wrong for every caller that wants the pieces themselves: the
 * counts in the side column, the source list, the social card, the JSON-LD
 * members and the Markdown rendering all want the flat list, and all five
 * spelled the same flatten-and-drop-nulls by hand.
 */
export function memberArticles(source: StorySource): Article[] {
  return [source.article, ...(source.more_from_newsroom ?? [])]
    .filter((article): article is Article => Boolean(article))
}

type Card = Pick<NonNullable<SynthesisRead['perspectives']>[number], 'is_commentary' | 'pieces_read'>

/**
 * The one reading a newsroom's block shows, out of the cards filed for it.
 *
 * A card is written from all of a newsroom's pieces on the story
 * (docs/decisions/0030), so there is one. Releases from before that are
 * immutable and carry up to two per newsroom, one for its reports and one
 * for its commentary; the block then shows the reports' card, and the
 * commentary's only when there is no other. Two stacked readings in one block
 * read as two verdicts on one newsroom.
 */
export function deskCard<T extends Card>(cards: readonly T[]): T | undefined {
  return cards.find(card => !card.is_commentary) ?? cards.find(card => card.is_commentary)
}

/**
 * How many pieces a card speaks for, when that is worth saying: more than one.
 *
 * Read off the card, never counted from the page. The page lists pieces the
 * card may not have read -- one without findings, a later arrival not yet
 * re-read, every piece of a release from before the card read them all -- and
 * a line counting those claimed a reading of articles nobody read.
 */
export function piecesRead(card: Card | undefined): number | null {
  const n = card?.pieces_read ?? 1
  return n > 1 ? n : null
}

/**
 * The in-page address of a masthead's block in the source list.
 *
 * «Was auffällt» names newsrooms, and each name jumps to that newsroom's
 * block rather than out to an article: the block holds all of its pieces and
 * the reading beside them, which is what a claim about how a newsroom covered
 * the story can be checked against. One function, so the link and the target
 * cannot drift apart.
 */
export function sourceAnchor(outletSlug: string): string {
  return `source-${outletSlug}`
}

/**
 * Whether a row of tiles must hold an empty frame to stay symmetric.
 *
 * A picture depends on the publisher crediting the photograph, which is decided
 * per article, so a row of two lands mismatched often. Two columns of text read
 * as a text row; one photograph beside one empty column reads as a fault, and
 * the owner's call (2026-09-12) is that the wordmark is the lesser flaw.
 *
 * The frame rather than the other symmetry -- hiding the picture the other tile
 * does have -- because that one spends a publisher's asset to tidy a layout,
 * and the credit work exists to be able to show those pictures at all.
 *
 * Only rows of two: a tile that stands alone has no neighbour to match, and
 * giving it a frame would print the wordmark where nothing was missing.
 */
export function rowNeedsPlaceholder(stories: readonly Pick<StoryCard, 'illustration_url'>[]): boolean {
  if (stories.length !== 2) return false
  const withImage = stories.filter(story => Boolean(story.illustration_url)).length
  return withImage === 1
}

/**
 * A card with its outlets in hand, which is what every tile draws from.
 *
 * The API names a card's outlets by slug and serves each outlet once per page
 * (`HomePage.outlets`), because the same few dozen outlets sit on nearly every
 * card and repeating them was most of the front page's weight. The tiles still
 * want the objects -- the tally places each dot by the outlet's study -- so
 * the page resolves them here, once, and the components never see a slug.
 */
export type ResolvedCard = StoryCard & { outlets: CardOutlet[] }
export type ResolvedSection = Omit<Section, 'stories'> & { stories: ResolvedCard[] }
export type ResolvedSubjectEntry = Omit<SubjectEntry, 'story'> & { story: ResolvedCard }
export type ResolvedSubject = Omit<Subject, 'entries'> & { entries: ResolvedSubjectEntry[] }
export interface ResolvedHomePage extends Omit<HomePage, 'lead' | 'sections' | 'subjects'> {
  lead: ResolvedCard | null
  subjects: ResolvedSubject[]
  sections: ResolvedSection[]
}

/**
 * Attach each card's outlets, in the order the API listed them, from whatever
 * list of outlets the page holds: the front page's own (`HomePage.outlets`) or
 * the full list from `/v1/outlets`, which the archive reads.
 *
 * A slug the page did not serve is dropped rather than drawn as a guess. The
 * API guarantees that cannot happen (services/api/tests/test_story_card.py);
 * should it regress, the tally shows one dot fewer than the story's count
 * instead of an invented one.
 */
export function cardResolver(outlets: readonly CardOutlet[] | null | undefined): (card: StoryCard) => ResolvedCard {
  const bySlug = new Map((outlets ?? []).map(outlet => [outlet.slug, outlet]))
  return card => ({
    ...card,
    outlets: (card.outlet_slugs ?? [])
      .map(slug => bySlug.get(slug))
      .filter((outlet): outlet is CardOutlet => Boolean(outlet))
  })
}

export function resolveHomePage(page: HomePage): ResolvedHomePage {
  const resolve = cardResolver(page.outlets)
  return {
    ...page,
    lead: page.lead ? resolve(page.lead) : null,
    subjects: (page.subjects ?? []).map(subject => ({
      ...subject,
      entries: (subject.entries ?? []).map(entry => ({ ...entry, story: resolve(entry.story) }))
    })),
    sections: (page.sections ?? []).map(section => ({
      ...section,
      stories: (section.stories ?? []).map(resolve)
    }))
  }
}
