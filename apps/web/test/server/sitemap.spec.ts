import { describe, expect, it, vi } from 'vitest'
import { Window } from 'happy-dom'
import type { ArchiveDay, OutletRead } from '../../app/client'
import {
  buildSitemapIndex,
  buildUrlset,
  monthsFromDays,
  pageEntries,
  parseSitemapFile,
  SITEMAP_FILE_PATH,
  publisherSlugs,
  sitemapResponse,
  storyEntries,
  xmlEscape
} from '../../server/utils/sitemap'

const SITE = 'https://unbubble.ch'

function day(date: string, last: string, count = 1): ArchiveDay {
  return { date, last_activity_at: last, story_count: count }
}

function outlet(slug: string, owner: string): OutletRead {
  return { slug, newsroom: { owner: { slug: owner } } } as unknown as OutletRead
}

/**
 * A real XML parse rather than string matching, so the assertions read the
 * file the way a crawler's parser does. A malformed document comes back with a
 * `parsererror` element instead of throwing, hence the check. happy-dom does
 * accept a bare `&`, which a strict parser rejects, so that is checked apart.
 */
function parseString(xml: string) {
  expect(xml).not.toMatch(/&(?!amp;|lt;|gt;|quot;|apos;)/)
  const doc = new new Window().DOMParser().parseFromString(xml, 'application/xml')
  expect(doc.getElementsByTagName('parsererror')).toHaveLength(0)
  return doc
}

const locs = (xml: string) => [...xml.matchAll(/<loc>([^<]*)<\/loc>/g)].map(m => m[1])

describe('monthsFromDays', () => {
  it('groups days by month across a year boundary, newest first, with each month\'s latest activity', () => {
    const months = monthsFromDays([
      day('2027-01-02', '2027-01-02T08:00:00Z'),
      day('2026-12-31', '2027-01-01T10:00:00.5Z'),
      day('2026-12-30', '2026-12-30T23:00:00.123456Z'),
      day('2026-11-03', '2026-11-03T09:00:00Z')
    ])
    expect(months).toEqual([
      { year: 2027, month: 1, lastmod: '2027-01-02T08:00:00Z' },
      // Compared as instants: the later value has fewer fractional digits.
      { year: 2026, month: 12, lastmod: '2027-01-01T10:00:00.5Z' },
      { year: 2026, month: 11, lastmod: '2026-11-03T09:00:00Z' }
    ])
  })
})

describe('buildSitemapIndex', () => {
  it('lists the pages file and one zero-padded file per month with its lastmod', () => {
    const xml = buildSitemapIndex(SITE, monthsFromDays([
      day('2026-12-10', '2026-12-10T12:00:00Z'),
      day('2026-09-18', '2026-10-04T17:17:35Z')
    ]))
    expect(parseString(xml).documentElement.tagName).toBe('sitemapindex')
    expect(locs(xml)).toEqual([
      `${SITE}/sitemap-pages.xml`,
      `${SITE}/sitemap-stories-2026-12.xml`,
      `${SITE}/sitemap-stories-2026-09.xml`
    ])
    expect(xml).toContain(`<loc>${SITE}/sitemap-stories-2026-09.xml</loc>\n    <lastmod>2026-10-04T17:17:35Z</lastmod>`)
    expect(xml).toContain(`<loc>${SITE}/sitemap-pages.xml</loc>\n    <lastmod>2026-12-10T12:00:00Z</lastmod>`)
  })
})

describe('parseSitemapFile', () => {
  it('accepts exactly the root paths the index emits', () => {
    expect(parseSitemapFile('/sitemap-pages.xml')).toEqual({ kind: 'pages' })
    expect(parseSitemapFile('/sitemap-stories-2026-09.xml')).toEqual({ kind: 'stories', year: 2026, month: 9 })
    for (const bad of ['/sitemap-stories-2026-13.xml', '/sitemap-stories-2026-00.xml', '/sitemap-stories-2026-9.xml', '/sitemap-stories-2026-09', '/sitemap-stories-2026-09.xml.gz', '/sitemaps/stories-2026-09.xml', '/sitemaps/pages.xml', 'sitemap-pages.xml', '/sitemap-pages', '']) {
      expect(parseSitemapFile(bad), bad).toBeNull()
    }
  })

  it('claims for the middleware only paths of a child file\'s shape', () => {
    expect(SITEMAP_FILE_PATH.test('/sitemap-pages.xml')).toBe(true)
    expect(SITEMAP_FILE_PATH.test('/sitemap-stories-2026-13.xml')).toBe(true)
    for (const other of ['/sitemap.xml', '/sitemap-foo.xml', '/de', '/sitemap-pages.xml/', '/de/sitemap-pages.xml']) {
      expect(SITEMAP_FILE_PATH.test(other), other).toBe(false)
    }
  })
})

describe('story urlset', () => {
  const xml = buildUrlset(SITE, storyEntries([{ slug: 'bundesrat-x', lastmod: '2026-12-10T12:12:37.059644Z' }]))
  const doc = parseString(xml)
  const urls = [...doc.getElementsByTagName('url')]

  it('names the story once per locale, each with all three versions and x-default', () => {
    expect(urls.map(u => u.getElementsByTagName('loc')[0]!.textContent)).toEqual([
      `${SITE}/de/story/bundesrat-x`,
      `${SITE}/fr/story/bundesrat-x`,
      `${SITE}/it/story/bundesrat-x`
    ])
    for (const url of urls) {
      const links = [...url.getElementsByTagName('xhtml:link')].map(l => [l.getAttribute('hreflang'), l.getAttribute('href')])
      expect(links).toEqual([
        ['de', `${SITE}/de/story/bundesrat-x`],
        ['fr', `${SITE}/fr/story/bundesrat-x`],
        ['it', `${SITE}/it/story/bundesrat-x`],
        ['x-default', `${SITE}/de/story/bundesrat-x`]
      ])
      expect(url.getElementsByTagName('lastmod')[0]!.textContent).toBe('2026-12-10T12:12:37.059644Z')
    }
  })

  it('carries no priority', () => {
    expect(xml).not.toContain('priority')
  })
})

describe('xml escaping', () => {
  it('escapes the five reserved characters', () => {
    expect(xmlEscape(`a&b<c>d"e'f`)).toBe('a&amp;b&lt;c&gt;d&quot;e&apos;f')
  })

  it('keeps the file well-formed whatever a slug or origin holds', () => {
    const xml = buildUrlset('https://example.ch/?a=1&b=2', [{ path: '/story/<x>&"y"', lastmod: null }])
    const doc = parseString(xml)
    expect(doc.getElementsByTagName('loc')[0]!.textContent).toBe('https://example.ch/?a=1&b=2/de/story/<x>&"y"')
    expect(storyEntries([{ slug: 'a b&c', lastmod: 'x' }])[0]!.path).toBe('/story/a%20b%26c')
  })
})

describe('pages', () => {
  it('lists each publisher once, however many outlets it owns', () => {
    expect(publisherSlugs([outlet('blick', 'ringier'), outlet('blick-romandie', 'ringier'), outlet('nzz', 'nzz')])).toEqual(['nzz', 'ringier'])
  })

  it('lists static pages, outlets, publishers and zero-padded archive months and days', () => {
    const entries = pageEntries(
      [outlet('blick', 'ringier'), outlet('blick-romandie', 'ringier')],
      [day('2026-12-05', '2026-12-06T01:00:00Z'), day('2026-09-18', '2026-10-04T17:17:35Z'), day('2026-09-01', '2026-09-02T00:00:00Z')]
    )
    const paths = entries.map(e => e.path)
    expect(paths).toEqual(expect.arrayContaining(['', '/outlet', '/impressum', '/outlet/blick', '/outlet/blick-romandie', '/publisher/ringier']))
    expect(paths.filter(p => p.startsWith('/publisher/'))).toEqual(['/publisher/ringier'])
    expect(entries.filter(e => e.path.startsWith('/archiv'))).toEqual([
      { path: '/archiv', lastmod: '2026-12-06T01:00:00Z' },
      { path: '/archiv/2026/12', lastmod: '2026-12-06T01:00:00Z' },
      { path: '/archiv/2026/09', lastmod: '2026-10-04T17:17:35Z' },
      { path: '/archiv/2026/12/05', lastmod: '2026-12-06T01:00:00Z' },
      { path: '/archiv/2026/09/18', lastmod: '2026-10-04T17:17:35Z' },
      { path: '/archiv/2026/09/01', lastmod: '2026-09-02T00:00:00Z' }
    ])
    const xml = buildUrlset(SITE, entries)
    expect(locs(xml)).toContain(`${SITE}/fr/archiv/2026/09/01`)
    expect(xml).not.toContain('priority')
  })
})

describe('sitemapResponse', () => {
  it('answers 503 with Retry-After, not a partial 200, when the API cannot be read', async () => {
    const error = vi.spyOn(console, 'error').mockImplementation(() => {})
    const failingClient = async () => {
      throw new Error('connect ECONNREFUSED')
    }
    const response = await sitemapResponse('stories 2026-12', async () => buildUrlset(SITE, storyEntries(await failingClient())))
    expect(response.status).toBe(503)
    expect(response.headers['retry-after']).toMatch(/^\d+$/)
    expect(response.headers['cache-control']).toBe('no-store')
    expect(response.body).not.toContain('<urlset')
    expect(error).toHaveBeenCalledOnce()
    error.mockRestore()
  })

  it('answers 404 for a file that does not exist and 200 with XML for one that does', async () => {
    expect((await sitemapResponse('x', async () => null)).status).toBe(404)
    const ok = await sitemapResponse('x', async () => '<urlset/>')
    expect(ok.status).toBe(200)
    expect(ok.headers['content-type']).toBe('application/xml; charset=utf-8')
    expect(ok.headers['cache-control']).toMatch(/^public, max-age=\d+$/)
  })
})
