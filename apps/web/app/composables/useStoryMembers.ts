import type { StoryCommentaryRead, StoryDetail, StorySource, SynthesisRead } from '~/client'
import { deskCard, memberArticles } from '#shared/domain/story'

type Article = NonNullable<StorySource['article']>
type Perspective = NonNullable<SynthesisRead['perspectives']>[number]

export interface StoryMember {
  /** The newsroom this piece was filed by, with its masthead and lean. */
  source: StorySource
  article: Article
  /** Stable list key: commentary and coverage share one article-id space. */
  key: string
  /** A piece about the subject that is not a report of the event (docs/ARCHITECTURE.md 6). */
  commentary: boolean
}

/**
 * A story's articles, once, for every part of the page that counts them.
 *
 * The API serves a story as newsrooms — one representative article beside
 * `more_from_newsroom` — because that is the unit the gate counts. Five places
 * then flattened that shape back into articles by hand to answer questions
 * about the pieces rather than the desks: who filed first, how many are
 * opinion, how many sit behind a paywall, where a newsroom named in the insight
 * should send the reader, and which reading belongs on which row. Four of them
 * dropped nulls slightly differently.
 *
 * Commentary is kept in the flat list but flagged, never folded in: it counts
 * towards no gate and no newsroom total, and the page's transparency claim
 * («7 Artikel, 3 Redaktionen») is exactly the number it must not move.
 */
export function useStoryMembers(story: Ref<StoryDetail | null | undefined>) {
  const sources = computed<StorySource[]>(() => story.value?.sources ?? [])

  /** Coverage only: the articles the gate counted. */
  const reports = computed<StoryMember[]>(() =>
    sources.value.flatMap(source =>
      memberArticles(source).map(article => ({
        source, article, key: String(article.id), commentary: false
      })))
  )

  /**
   * A commentary link wearing a source's shape, so one list can carry both.
   * The synthetic source has no siblings and no syndicated copies: a commentary
   * is one piece from one desk, and inventing the rest would let it reach code
   * that counts.
   */
  function asMember(link: StoryCommentaryRead): StoryMember | null {
    if (!link.article) return null
    return {
      source: {
        newsroom: link.newsroom,
        outlet: link.outlet,
        lean: link.lean,
        article: link.article,
        more_from_newsroom: [],
        syndicated_copies: [],
        republished_as: []
      } as StorySource,
      article: link.article,
      key: `commentary:${link.article.id}`,
      commentary: true
    }
  }

  const commentary = computed<StoryMember[]>(() =>
    (story.value?.commentary ?? []).map(asMember).filter((m): m is StoryMember => m !== null)
  )

  const members = computed<StoryMember[]>(() => [...reports.value, ...commentary.value])

  function publishedAt(member: StoryMember): number {
    return member.article.published_at ? Date.parse(member.article.published_at) : 0
  }

  /** Dated coverage in publication order. Undated pieces cannot be first or last. */
  const chronological = computed<StoryMember[]>(() =>
    reports.value.filter(publishedAt).sort((a, b) => publishedAt(a) - publishedAt(b))
  )
  const firstReport = computed<StoryMember | undefined>(() => chronological.value[0])
  const lastReport = computed<StoryMember | undefined>(() => chronological.value.at(-1))
  /** Who published first, across every source regardless of how the page groups them. */
  const firstReporterId = computed<string | null>(() => firstReport.value?.article.id ?? null)

  const opinionCount = computed(() => reports.value.filter(m => m.article.is_opinion).length)
  const paywalledCount = computed(() => reports.value.filter(m => m.article.paywalled).length)

  /** Outlet slug -> newsroom id, for every masthead this story knows. */
  const newsroomOf = computed<Record<string, string>>(() => {
    const out: Record<string, string> = {}
    for (const outlet of story.value?.outlets ?? []) out[outlet.slug] = outlet.newsroom?.id ?? outlet.id
    for (const source of sources.value) out[source.outlet.slug] = source.newsroom.id
    return out
  })

  /**
   * The reading for the block a member leads: written per *newsroom* by
   * Stage 2, but keyed by whichever masthead the model saw. Blick's row carried
   * no reading because the paragraph was filed under `blick-romandie`, the same
   * desk's other masthead — which is why the newsroom id alone is not enough to
   * look one up. So: the article's own masthead first, then the row's, then any
   * masthead of the same newsroom; among a masthead's cards, `deskCard` picks.
   */
  function perspectiveFor(member: StoryMember): Perspective | undefined {
    const all = story.value?.synthesis?.perspectives ?? []
    for (const slug of mastheadsOf(member)) {
      const direct = deskCard(all.filter(p => p.outlet_slug === slug))
      if (direct) return direct
    }
    const newsroom = member.source.newsroom.id
    return deskCard(all.filter(p => newsroomOf.value[p.outlet_slug] === newsroom))
  }

  /**
   * Every masthead slug that has a block in the source list, so «Was auffällt»
   * links a name in-page only where there is something to land on. A masthead
   * with no piece of its own here -- a syndicated copy, say -- keeps the
   * profile link. Every lens lists every member, so the set does not depend on
   * the lens the reader picked.
   */
  const anchoredSlugs = computed<string[]>(() => [...new Set(members.value.flatMap(mastheadsOf))])

  return {
    members,
    reports,
    commentary,
    publishedAt,
    firstReport,
    lastReport,
    firstReporterId,
    opinionCount,
    paywalledCount,
    perspectiveFor,
    anchoredSlugs
  }
}

/**
 * The mastheads a member stands for: its article's own, then the row's. They
 * differ when a newsroom's further piece ran under its other masthead.
 */
export function mastheadsOf(member: StoryMember): string[] {
  return [...new Set([member.article.outlet?.slug, member.source.outlet.slug])]
    .filter((slug): slug is string => Boolean(slug))
}
