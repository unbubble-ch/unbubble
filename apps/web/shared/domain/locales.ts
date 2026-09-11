import type { Language } from '~/client'

/**
 * The three languages this site exists in, and everything that follows from
 * the list.
 *
 * Trilingual by construction (docs/product.md 8.1): every story, every page and
 * every synthesis exists in all three, so the list is not a configuration
 * option but a property of the product. It was written out in eleven files and
 * the union type behind it declared five times, which is one place per file
 * where a fourth region would have to be remembered.
 */
export const LANGUAGES = ['de', 'fr', 'it'] as const

export type Locale = (typeof LANGUAGES)[number]

/**
 * A compile-time tie to the API's own `Language` enum: if the served union
 * ever gains or loses a region, this alias resolves to `never` and the build
 * stops, rather than a page quietly rendering two thirds of the country.
 */
export type LocaleMatchesServedLanguage = [Locale] extends [Language]
  ? ([Language] extends [Locale] ? true : never)
  : never

/** Narrows a route parameter, an `Accept-Language` fragment or a JSON key. */
export function isLocale(value: unknown): value is Locale {
  return LANGUAGES.includes(value as Locale)
}

/**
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

/** Dates and times, in Swiss time, formatted the same way everywhere. */
export function swissDateFormat(
  locale: string,
  options: Intl.DateTimeFormatOptions
): Intl.DateTimeFormat {
  return new Intl.DateTimeFormat(swissLocale(locale), { timeZone: SITE_TIME_ZONE, ...options })
}
