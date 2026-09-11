/**
 * Dates and times, in Swiss time, formatted the same way everywhere.
 *
 * The timezone is pinned rather than inherited. Left unset, `Intl` uses the
 * host's zone -- and the two hosts disagree: the web container runs in UTC
 * while a reader in Switzerland is on CET or CEST. Server and client then
 * render the same instant as different text, which Vue reports as a hydration
 * mismatch and repairs by re-rendering the tree. It cost a story page
 * "So., 11:44 - Mo., 19:30" against "So., 13:44 - Mo., 21:30" on every load.
 *
 * Zurich rather than the reader's own zone, because the times on this site
 * describe when Swiss newsrooms published, and a reader abroad is better
 * served by the newsroom's clock than by their own.
 */
export const SITE_TIME_ZONE = 'Europe/Zurich'

/** The site's three languages in their Swiss variants: de-CH, fr-CH, it-CH. */
export function swissLocale(locale: string): string {
  return `${locale}-CH`
}

export function swissDateFormat(
  locale: string,
  options: Intl.DateTimeFormatOptions
): Intl.DateTimeFormat {
  return new Intl.DateTimeFormat(swissLocale(locale), { timeZone: SITE_TIME_ZONE, ...options })
}
