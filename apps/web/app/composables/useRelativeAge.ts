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
