import type { StorySummary, StorySource } from '~/client'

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
export function rowNeedsPlaceholder(stories: StorySummary[]): boolean {
  if (stories.length !== 2) return false
  const withImage = stories.filter(story => Boolean(story.preview_image)).length
  return withImage === 1
}
