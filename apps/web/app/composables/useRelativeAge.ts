/**
 * How long ago something was published, at the granularity the age deserves:
 * minutes for something an hour old, days for something from last week.
 *
 * Intl does the localisation, so this reads correctly in all three languages
 * without a table of strings — "vor 5 Stunden", "il y a 5 heures", "5 ore fa".
 */
const STEPS: [Intl.RelativeTimeFormatUnit, number][] = [
  ['minute', 60],
  ['hour', 3600],
  ['day', 86400],
  ['week', 604800],
  ['month', 2629800]
]

export function relativeAge(
  published: string | null | undefined,
  locale: string,
  now = Date.now()
): string | null {
  if (!published) return null
  const seconds = (now - new Date(published).getTime()) / 1000
  const format = new Intl.RelativeTimeFormat(locale, { numeric: 'auto' })
  let chosen = STEPS[0]!
  for (const step of STEPS) {
    if (seconds >= step[1]) chosen = step
  }
  // Never "in 0 minutes": a clock skew between us and a publisher's feed
  // should not read as a story from the future.
  return format.format(-Math.max(1, Math.round(seconds / chosen[1])), chosen[0])
}

/**
 * Half a day. Below that the first report and the latest wave read as the same
 * news, and "aktualisiert" on nearly every broad story would stop meaning
 * anything; above it, a card dated by its first article would call a story
 * old that the page ranked for being covered today.
 */
const UPDATED_AFTER_MS = 12 * 3600 * 1000

/**
 * The age a front-page card shows, and whether it is an update.
 *
 * The page ranks a story by `active_at` — since when three newsrooms have been
 * writing about it (docs/decisions/0017) — so a four-day-old story can lead
 * because it was covered this morning. Showing "vor 4 Tagen" on it would
 * contradict the ranking in front of the reader; "aktualisiert vor 5 Stunden"
 * says why it is there.
 */
export function storyAge(
  story: { first_published_at?: string | null, active_at?: string | null },
  locale: string,
  now = Date.now()
): { age: string | null, updated: boolean } {
  const first = story.first_published_at
  const active = story.active_at
  const updated = Boolean(
    first && active && new Date(active).getTime() - new Date(first).getTime() >= UPDATED_AFTER_MS
  )
  return { age: relativeAge(updated ? active : first, locale, now), updated }
}

/** `storyAge`, rendered: the label a front-page card prints beside its headline. */
export function useStoryAge(
  story: () => { first_published_at?: string | null, active_at?: string | null }
) {
  const { t, locale } = useI18n()
  const renderedAt = useRenderedAt()
  return computed(() => {
    const { age, updated } = storyAge(story(), locale.value, renderedAt.value)
    return age && updated ? t('story.updatedAge', { age }) : age
  })
}
