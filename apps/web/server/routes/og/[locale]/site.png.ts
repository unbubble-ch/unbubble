/**
 * The default social card, for every page that is not a story: the wordmark,
 * the tagline in the page's language, and the three languages the site speaks.
 */
import { isLocale } from '#shared/domain/locales'

export default defineEventHandler(async (event) => {
  const locale = getRouterParam(event, 'locale')
  if (!isLocale(locale)) throw createError({ statusCode: 404 })

  ogHeaders(event)
  return cachedOgPng(`site:${locale}`, async () => sheet([
    el('div', { display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end' }, [
      wordmark(40),
      eyebrow('unbubble.ch')
    ]),
    el('div', { display: 'flex', flexGrow: 1, flexDirection: 'column', justifyContent: 'center', gap: 28 }, [
      tag(msg(locale, 'nav.feed')),
      el('div', {
        fontFamily: SERIF,
        fontWeight: 500,
        fontSize: 72,
        lineHeight: 1.08,
        letterSpacing: '-0.005em',
        maxWidth: 1000
      }, msg(locale, 'site.tagline')),
      el('div', { fontSize: 26, lineHeight: 1.35, color: INK_500, maxWidth: 900 }, msg(locale, 'site.description'))
    ]),
    el('div', { display: 'flex', justifyContent: 'space-between', borderTop: `3px solid ${INK}`, paddingTop: 18 }, [
      eyebrow('Deutsch · Français · Italiano'),
      eyebrow(msg(locale, 'nav.methodology'))
    ])
  ]))
})
