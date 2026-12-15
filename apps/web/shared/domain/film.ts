import type { Locale } from './locales'

/**
 * The welcome film: where its three language versions are served from.
 *
 * The files sit beside the story illustrations, in the same public-read
 * bucket and behind the same same-origin `/illustrations/` proxy, so the page
 * opens no third-party connection and the CSP needs no media source of its
 * own. Locally the dev server serves the same path from
 * `public/illustrations/`. The film project itself lives outside this
 * repository because its source assets include third-party media.
 *
 * The proxy serves everything under that path as immutable for a year, so a
 * new cut of the film must get a new version here, never the old name.
 */
export const FILM_VERSION = '2026-12'

const BASE = '/illustrations/films'

export interface FilmSources {
  /** H.264 in MP4, the one format every browser and phone plays. */
  video: string
  /** A still from the film, shown until it plays. */
  poster: string
}

export function filmSources(locale: Locale): FilmSources {
  const name = `${BASE}/welcome-${FILM_VERSION}-${locale}`
  return { video: `${name}.mp4`, poster: `${name}.jpg` }
}

/**
 * The query parameter that opens the film over the front page, for a link in a
 * newsletter or a post: `unbubble.ch/de?video`. Its value is ignored.
 */
export const FILM_QUERY = 'video'
