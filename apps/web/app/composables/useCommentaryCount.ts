/**
 * «3 Einordnungen»: how many pieces the story page lists under «Zum Thema».
 *
 * The pieces that argue, explain or ask about an event are what unbubble most
 * wants a reader to open, so a card says it has them. Plain text in the meta
 * row, beside the newsroom count and in the same weight, because a coloured
 * badge or an icon would make it the loudest thing on a quiet card.
 *
 * Null when there are none: "0 Einordnungen" on most cards would be noise,
 * and an absent label already says it. The number is the API's
 * (`commentary_count`), counted from the list the story page renders, so the
 * card and the page agree by construction.
 */
export function useCommentaryCount(story: () => { commentary_count?: number | null }) {
  const { t } = useI18n()
  return computed(() => {
    const n = story().commentary_count ?? 0
    return n > 0 ? t('story.commentaryCount', { n }, n) : null
  })
}
