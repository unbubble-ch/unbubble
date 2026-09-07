import satori from 'satori'
import { Resvg } from '@resvg/resvg-js'
import de from '../../i18n/locales/de.json'
import fr from '../../i18n/locales/fr.json'
import it from '../../i18n/locales/it.json'

/**
 * Social preview images, drawn by us rather than borrowed from a publisher.
 *
 * The og:image used to be the lead article's own preview picture, hotlinked.
 * That put one newsroom's photograph on a card about *eight* newsrooms, under
 * our name -- the opposite of what the page says (CLAUDE.md 1.3), and a card
 * a publisher could reasonably object to. What a story page adds to the
 * articles it links to is the shape of the coverage: how many newsrooms, on
 * which sides, in which language regions. So that is what the card shows, in
 * the site's own ink-on-paper grammar, with nothing of the publishers' in it.
 *
 * Rendered on demand with satori (HTML-ish tree -> SVG) and resvg (SVG -> PNG),
 * from the same two typefaces the site uses. The fonts are bundled as server
 * assets: satori cannot read a `font-family` from the page, and shipping them
 * with the image route keeps the card identical wherever it is rendered.
 */

export const OG_WIDTH = 1200
export const OG_HEIGHT = 630

export type OgLocale = 'de' | 'fr' | 'it'
export const OG_LOCALES: readonly OgLocale[] = ['de', 'fr', 'it']

export function asOgLocale(value: unknown): OgLocale | null {
  return OG_LOCALES.includes(value as OgLocale) ? (value as OgLocale) : null
}

const MESSAGES: Record<OgLocale, Record<string, unknown>> = { de, fr, it }

/** The ink/paper tokens from main.css, repeated here because satori sees no CSS. */
export const INK = '#161513'
export const INK_500 = '#7A776F'
export const INK_300 = '#BDB9AE'
export const PAPER = '#FCFBF8'
export const PAPER_2 = '#F4F2EC'
export const MARKER = '#F5E15A'

export const SERIF = 'Newsreader'
export const GROTESK = 'Schibsted Grotesk'

/** A leaf or node in satori's element tree. */
export type OgNode = string | { type: string, props: Record<string, unknown> & { children?: OgNode | OgNode[] } }

export function el(type: string, style: Record<string, unknown>, children?: OgNode | OgNode[]): OgNode {
  return { type, props: { style, children } }
}

/** Read a message like `story.articleCount` and pick the plural form for `n`. */
export function msg(locale: OgLocale, path: string, params: Record<string, string | number> = {}, n?: number): string {
  let cursor: unknown = MESSAGES[locale]
  for (const key of path.split('.')) {
    cursor = (cursor as Record<string, unknown> | undefined)?.[key]
  }
  let text = typeof cursor === 'string' ? cursor : path
  if (n !== undefined && text.includes('|')) {
    const forms = text.split('|').map(s => s.trim())
    text = (n === 1 ? forms[0] : forms[forms.length - 1]) ?? text
  }
  return text.replace(/\{(\w+)\}/g, (_, key: string) => String(params[key] ?? `{${key}}`))
}

let fontsPromise: Promise<{ name: string, data: ArrayBuffer, weight: 400 | 500 | 600, style: 'normal' }[]> | null = null

/**
 * The typefaces, loaded once per process from the server assets. Newsreader
 * 500 is the headline weight; the grotesk carries meta at 400 and labels at
 * 600 -- the same three cuts the page itself relies on most.
 */
export function ogFonts() {
  fontsPromise ??= (async () => {
    const storage = useStorage('assets:server')
    const read = async (file: string): Promise<ArrayBuffer> => {
      const raw = await storage.getItemRaw<Uint8Array | ArrayBuffer>(`fonts/${file}`)
      if (!raw) throw createError({ statusCode: 500, statusMessage: `font asset missing: ${file}` })
      if (raw instanceof ArrayBuffer) return raw
      const view = raw as Uint8Array
      return view.buffer.slice(view.byteOffset, view.byteOffset + view.byteLength) as ArrayBuffer
    }
    return [
      { name: SERIF, data: await read('Newsreader-500.ttf'), weight: 500 as const, style: 'normal' as const },
      { name: GROTESK, data: await read('SchibstedGrotesk-400.ttf'), weight: 400 as const, style: 'normal' as const },
      { name: GROTESK, data: await read('SchibstedGrotesk-600.ttf'), weight: 600 as const, style: 'normal' as const }
    ]
  })()
  return fontsPromise
}

export async function renderOgPng(tree: OgNode): Promise<Uint8Array> {
  const svg = await satori(tree as never, {
    width: OG_WIDTH,
    height: OG_HEIGHT,
    fonts: await ogFonts()
  })
  const png = new Resvg(svg, { fitTo: { mode: 'width', value: OG_WIDTH } }).render().asPng()
  return new Uint8Array(png)
}

/**
 * Rendered cards, kept for an hour. Rendering costs ~100 ms of CPU, which is
 * the one thing on this site a stranger can make us spend by asking: a
 * scripted loop over story URLs would otherwise turn the card route into a
 * cheap way to pin the web container. Bounded so it cannot grow without end.
 */
const CARD_TTL_MS = 60 * 60 * 1000
const CARD_CACHE_MAX = 500
const cards = new Map<string, { at: number, png: Uint8Array }>()

export async function cachedOgPng(key: string, render: () => Promise<OgNode>): Promise<Uint8Array> {
  const hit = cards.get(key)
  if (hit && Date.now() - hit.at < CARD_TTL_MS) return hit.png
  const png = await renderOgPng(await render())
  if (cards.size >= CARD_CACHE_MAX) {
    const oldest = cards.keys().next().value
    if (oldest !== undefined) cards.delete(oldest)
  }
  cards.set(key, { at: Date.now(), png })
  return png
}

/** The paper sheet every card sits on: full bleed, generous margins, a rule at the top. */
export function sheet(children: OgNode[]): OgNode {
  return el('div', {
    display: 'flex',
    flexDirection: 'column',
    width: '100%',
    height: '100%',
    padding: '56px 64px 52px',
    backgroundColor: PAPER,
    color: INK,
    fontFamily: GROTESK
  }, children)
}

/** The wordmark: the one serif that is not a headline. */
export function wordmark(size = 40): OgNode {
  return el('div', { fontFamily: SERIF, fontWeight: 500, fontSize: size, letterSpacing: '-0.02em', lineHeight: 1 }, 'unbubble')
}

/** The inverted rubric tag the front page teaches: small caps, paper on ink. */
export function tag(text: string, inverted = true): OgNode {
  return el('div', {
    display: 'flex',
    alignSelf: 'flex-start',
    backgroundColor: inverted ? INK : PAPER,
    color: inverted ? PAPER : INK,
    fontSize: 17,
    fontWeight: 600,
    letterSpacing: '0.09em',
    textTransform: 'uppercase',
    lineHeight: 1,
    padding: '10px 12px 9px'
  }, text)
}

/** A measured label: small grotesk caps, tracked, muted. */
export function eyebrow(text: string, size = 17): OgNode {
  return el('div', {
    fontSize: size,
    fontWeight: 600,
    letterSpacing: '0.1em',
    textTransform: 'uppercase',
    color: INK_500,
    lineHeight: 1
  }, text)
}

export function ogHeaders(event: Parameters<typeof setHeader>[0]) {
  setHeader(event, 'content-type', 'image/png')
  // Shared once, a card is fetched by every platform that unfurls the link;
  // an hour keeps re-renders rare while still letting a corrected title through.
  setHeader(event, 'cache-control', 'public, max-age=3600, s-maxage=3600')
}
