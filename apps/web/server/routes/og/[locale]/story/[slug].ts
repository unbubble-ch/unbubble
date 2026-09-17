import { getStory } from '~/client/sdk.gen'
import { spectrumModel, zoneOf, type LeanSide, type SpectrumPoint } from '#shared/domain/spectrum'
import { isBlindSpot } from '#shared/domain/flags'
import { isLocale, LANGUAGES } from '#shared/domain/locales'
import type { StoryDetail } from '~/client'
import { clampDescription } from '~/utils/seo'

/**
 * A story's social card: the neutral headline, the coverage counts, the
 * three-field tally and the language regions -- what the page adds to the
 * articles it links to, and nothing that belongs to a publisher.
 */

const ZONES: LeanSide[] = ['left', 'centre', 'right']

/**
 * Long headlines step down rather than being cut: a card that ends in an
 * ellipsis has lost the one thing it exists to carry.
 */
function titleSizeFor(title: string): number {
  if (title.length > 110) return 40
  if (title.length > 70) return 46
  return 54
}

/**
 * One newsroom that reported, as one filled dot -- the same tally as the page.
 * A card has no hover and no legend, so the measured/classified distinction the
 * page carries in words cannot be drawn here at all; a hollow dot would read as
 * a newsroom that stayed silent, which is the opposite of what the mark means.
 */
function dot(): OgNode {
  return el('div', { width: 18, height: 18, borderRadius: 9, backgroundColor: INK })
}

/** The field's tally, or a dash where nobody is -- dotted when the absence is a claim. */
function field(points: SpectrumPoint[], gap: boolean, label: string): OgNode {
  const body = points.length
    ? el('div', { display: 'flex', flexWrap: 'wrap', justifyContent: 'center', gap: 8, maxWidth: 6 * 26, padding: '0 8px' }, points.map(() => dot()))
    // The same plain dash as the page: satori knows only solid and dashed
    // borders, and a dotted one threw on every story with a flagged side.
    // The claim is carried by the marker on the label below.
    : el('div', { width: 22, height: 0, borderTop: `2px solid ${INK_300}` })
  return el('div', { display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'flex-end', gap: 12, width: 150 }, [
    el('div', { display: 'flex', alignItems: 'center', justifyContent: 'center', height: 44 }, [body]),
    el('div', {
      fontSize: 14,
      fontWeight: 600,
      letterSpacing: '0.08em',
      textTransform: 'uppercase',
      color: points.length ? INK : INK_500,
      backgroundColor: gap ? MARKER : 'transparent',
      padding: gap ? '2px 6px' : 0
    }, label)
  ])
}

export default defineEventHandler(async (event) => {
  const locale = getRouterParam(event, 'locale')
  // The file is `[slug].ts`, not `[slug].png.ts`: Nitro does not bind a
  // dynamic segment that carries a suffix, so the extension is stripped here.
  const slug = (getRouterParam(event, 'slug') ?? '').replace(/\.png$/, '')
  if (!isLocale(locale) || !slug || !/^[a-z0-9-]+$/.test(slug)) throw createError({ statusCode: 404 })
  ogHeaders(event)
  return cachedOgPng(`story:${locale}:${slug}`, async () => {
    let story: StoryDetail
    try {
      const { data } = await getStory({ client: apiClient(), path: { slug }, query: { lang: locale }, throwOnError: true })
      story = data
    } catch {
      throw createError({ statusCode: 404 })
    }

    const model = spectrumModel(story.outlets)
    const fields: Record<LeanSide, SpectrumPoint[]> = { left: [], centre: [], right: [] }
    for (const point of model.bins.flatMap(bin => bin.points)) fields[zoneOf(point, model)].push(point)
    for (const zone of ZONES) fields[zone].push(...model.editorial[zone])
    const flags = story.coverage?.flags ?? []
    const gap: Record<LeanSide, boolean> = {
      left: isBlindSpot(flags, 'left'),
      centre: false,
      right: isBlindSpot(flags, 'right')
    }

    const byLanguage = story.coverage?.by_language ?? {}
    const tracked = story.coverage?.newsrooms_tracked ?? {}

    const title = story.title ?? ''
    const titleSize = titleSizeFor(title)
    // The shared facts beneath, cut at a sentence: a card with only a
    // headline read as sparse (owner, 2026-09-07), and the abstract is what
    // the reader sees first on the page anyway.
    const abstract = clampDescription(story.synthesis?.shared_facts ?? story.summary, 210)

    const counts = `${msg(locale, 'story.articleCount', { n: story.article_count }, story.article_count)} · ${msg(locale, 'story.newsroomCount', { n: story.newsroom_count }, story.newsroom_count)}`

    const tree = sheet([
      el('div', { display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end' }, [
        wordmark(40),
        eyebrow(counts)
      ]),
      el('div', { display: 'flex', flexGrow: 1, flexDirection: 'column', justifyContent: 'center', gap: 22, paddingTop: 20, paddingBottom: 20 }, [
        el('div', {
          fontFamily: SERIF,
          fontWeight: 500,
          fontSize: titleSize,
          lineHeight: 1.12,
          letterSpacing: '-0.005em',
          lineClamp: abstract ? 2 : 3,
          textOverflow: 'ellipsis'
        }, title),
        ...(abstract
          ? [el('div', {
              fontFamily: SERIF,
              fontSize: 26,
              lineHeight: 1.35,
              color: INK_500,
              lineClamp: 3,
              textOverflow: 'ellipsis',
              maxWidth: 1040
            }, abstract)]
          : [])
      ]),
      el('div', { display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', borderTop: `3px solid ${INK}`, paddingTop: 22, gap: 40 }, [
        el('div', { display: 'flex', flexDirection: 'column', gap: 14 }, [
          eyebrow(msg(locale, 'spectrum.title'), 14),
          el('div', { display: 'flex' }, ZONES.map((zone, index) =>
            el('div', { display: 'flex', borderLeft: index ? `1px solid ${INK_300}` : 'none' }, [
              field(fields[zone], gap[zone], msg(locale, `spectrum.${zone}`))
            ])
          ))
        ]),
        el('div', { display: 'flex', flexDirection: 'column', gap: 14, alignItems: 'flex-end' }, [
          eyebrow(msg(locale, 'story.languageRegions'), 14),
          el('div', { display: 'flex', flexDirection: 'column', gap: 6, alignItems: 'flex-end' }, LANGUAGES.map((code) => {
            const n = byLanguage[code] ?? 0
            const total = tracked[code] ?? 0
            return el('div', { display: 'flex', fontSize: 20, color: n ? INK : INK_500, alignItems: 'baseline' }, [
              el('div', { width: 36, fontWeight: 600, justifyContent: 'flex-end', display: 'flex' }, `${n}`),
              el('div', { width: 54, color: INK_500, fontSize: 17, paddingLeft: 8 }, `/ ${total}`),
              el('div', { width: 210 }, msg(locale, `coverage.region_${code}`))
            ])
          }))
        ])
      ])
    ])
    return tree
  })
})
