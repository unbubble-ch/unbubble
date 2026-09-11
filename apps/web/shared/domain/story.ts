import type { StorySource } from '~/client'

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
