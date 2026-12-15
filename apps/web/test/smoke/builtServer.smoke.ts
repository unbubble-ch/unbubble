import { spawn, type ChildProcess } from 'node:child_process'
import { existsSync } from 'node:fs'
import { createServer, type Server } from 'node:http'
import type { AddressInfo } from 'node:net'
import { resolve } from 'node:path'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import type {
  AiReport, ArchiveDay, ArchiveDayPage, HomePage, OutletDetail, OutletRead, PageStoryCard, PublisherDetail,
  StoryDetail
} from '../../app/client/types.gen'
import de from '../../i18n/locales/de.json'

/**
 * The head of the production build, checked against the production build.
 *
 * `nuxt dev` is not evidence for anything in here: the placeholder title the
 * build shipped on outlet pages showed in dev on every data-driven page, so dev
 * could tell neither the broken page from the working ones nor a fix from the
 * defect (`composables/usePageHead.ts` has the mechanism). What a crawler reads
 * is what `.output/server/index.mjs` renders, so that is what runs: against a
 * stub API on a random port, with fixtures that follow the generated client's
 * types, and with a public origin that differs from the address the test
 * connects to, so a canonical copied off the request cannot pass.
 */
const WEB = resolve(import.meta.dirname, '../..')
const ENTRY = resolve(WEB, '.output/server/index.mjs')
const ORIGIN = 'https://smoke.unbubble.test'
const LOADING = ['Wird geladen', 'Chargement', 'Caricamento']

// --- fixtures ---------------------------------------------------------------

const owner = { id: 'o-1', name: 'Fixture Medien AG', slug: 'fixture-medien', ownership_type: 'private_company' as const }
const newsroom = { id: 'n-1', name: 'Fixture Redaktion', slug: 'fixture-redaktion', city: 'Zürich', owner }

const outletRead = {
  id: 'out-1',
  name: 'Fixture Zeitung',
  slug: 'fixture-zeitung',
  url: 'https://zeitung.example',
  language: 'de',
  cadence: 'daily',
  paywall_model: 'free',
  lean_left_max: -15,
  lean_right_min: 15,
  newsroom,
  ratings: []
} satisfies OutletRead

const publisher = {
  id: 'o-1',
  name: owner.name,
  slug: owner.slug,
  ownership_type: 'private_company',
  notes_md: 'Fixture Medien AG gibt die Fixture Zeitung heraus.\nDer Satz steht nur im Test.',
  newsrooms: [{ id: newsroom.id, name: newsroom.name, slug: newsroom.slug, outlets: [outletRead] }]
} satisfies PublisherDetail

const outlet = {
  ...outletRead,
  publisher,
  description_md: {
    de: 'Eine **erfundene** Tageszeitung, die nur in diesem Test erscheint.',
    fr: 'Un quotidien inventé, qui ne paraît que dans ce test.',
    it: 'Un quotidiano inventato, che esiste solo in questo test.'
  }
} satisfies OutletDetail

const story = {
  id: 's-1',
  slug: 'fixture-ereignis',
  title: 'Ein Ereignis, das nur im Test geschieht',
  status: 'published',
  kind: 'event',
  article_count: 1,
  newsroom_count: 1,
  first_published_at: '2026-12-01T08:00:00Z',
  archive_date: '2026-12-01',
  summary: 'Die Zusammenfassung des erfundenen Ereignisses, wie sie der Test erwartet.',
  outlets: [outletRead],
  sources: [{
    article: {
      id: 'a-1',
      title: 'Was die Fixture Zeitung schreibt',
      url: 'https://zeitung.example/artikel',
      language: 'de',
      outlet: outletRead,
      published_at: '2026-12-01T08:00:00Z'
    },
    newsroom,
    outlet: outletRead
  }]
} satisfies StoryDetail

const card = {
  id: story.id,
  slug: story.slug,
  title: story.title,
  article_count: 1,
  newsroom_count: 1,
  summary: story.summary,
  first_published_at: story.first_published_at,
  outlet_slugs: [outletRead.slug]
}

const home = { lead: card, sections: [], outlets: [], subjects: [] } satisfies HomePage
const storyPage = { items: [card], limit: 50, offset: 0, total: 1 } satisfies PageStoryCard

// Three days with stories across a month boundary, newest first as the API
// lists them, and a gap between 1 and 10 December that the day page skips.
const archiveDays = [
  { date: '2026-12-10', story_count: 1, last_activity_at: '2026-12-10T12:00:00Z' },
  { date: '2026-12-01', story_count: 1, last_activity_at: '2026-12-01T12:00:00Z' },
  { date: '2026-11-30', story_count: 1, last_activity_at: '2026-11-30T12:00:00Z' }
] satisfies ArchiveDay[]

const archiveDay = {
  date: '2026-12-01',
  items: [card],
  previous_date: '2026-11-30',
  next_date: '2026-12-10'
} satisfies ArchiveDayPage

// With a decision model in the list, so the page's description is the one
// that depends on the report rather than the one it shows without it.
const aiReport = {
  cost: { paid_usd: 1, alternative_model: 'm', alternative_chf: 1, alternative_input_rate_chf: 1, alternative_output_rate_chf: 1 },
  footprint: { billed_prompt_tokens: 1, kwh: 1, litres: 1, grams_co2: 1, streaming_hours: 1, beef_grams: 1 },
  fulltext_retention_days: 30,
  generated_at: '2026-12-01T08:00:00Z',
  human_approves_every_text: false,
  models: [{ job: 'synthesis', model: 'm' }, { job: 'decisions', model: 'd' }],
  perspective_max_pieces: 3,
  prompts: [],
  quote_max_words: 25,
  usage: { window_days: 30, calls: 1, prompt_tokens: 1, cached_prompt_tokens: 0, completion_tokens: 1 }
} satisfies AiReport

/** The endpoints the tested pages and their Markdown twins call. */
function route(path: string): unknown {
  if (path === `/v1/stories/${story.slug}`) return story
  if (path === '/v1/stories') return storyPage
  if (path === '/v1/frontpage') return home
  if (path === '/v1/outlets') return [outletRead]
  if (path === `/v1/outlets/${outlet.slug}`) return outlet
  if (path === `/v1/publishers/${publisher.slug}`) return publisher
  if (path === '/v1/archive/days') return archiveDays
  if (path === `/v1/archive/days/${archiveDay.date}`) return archiveDay
  if (path === '/v1/ai') return aiReport
  return undefined
}

// --- servers ----------------------------------------------------------------

let api: Server
let web: ChildProcess
let base = ''
let webLog = ''

function listen(server: Server): Promise<number> {
  return new Promise((done, fail) => {
    server.once('error', fail)
    server.listen(0, '127.0.0.1', () => done((server.address() as AddressInfo).port))
  })
}

async function freePort(): Promise<number> {
  const probe = createServer()
  const port = await listen(probe)
  await new Promise(done => probe.close(done))
  return port
}

async function waitUntilUp(url: string, deadline: number): Promise<void> {
  while (Date.now() < deadline) {
    if (web.exitCode !== null) throw new Error(`The built server exited with ${web.exitCode}:\n${webLog}`)
    try {
      await fetch(url, { redirect: 'manual' })
      return
    } catch {
      await new Promise(done => setTimeout(done, 100))
    }
  }
  throw new Error(`The built server did not answer within the deadline:\n${webLog}`)
}

beforeAll(async () => {
  if (!existsSync(ENTRY)) {
    throw new Error(`${ENTRY} does not exist. This test checks the production build: run \`make web-build\` first.`)
  }

  api = createServer((request, response) => {
    const body = route(new URL(request.url ?? '/', 'http://stub').pathname)
    response.writeHead(body === undefined ? 404 : 200, { 'content-type': 'application/json' })
    response.end(JSON.stringify(body ?? { detail: 'Not Found' }))
  })
  const apiPort = await listen(api)
  const webPort = await freePort()
  base = `http://127.0.0.1:${webPort}`

  web = spawn(process.execPath, [ENTRY], {
    cwd: WEB,
    env: {
      ...process.env,
      NODE_ENV: 'production',
      HOST: '127.0.0.1',
      PORT: String(webPort),
      NUXT_PUBLIC_SITE_URL: ORIGIN,
      NUXT_API_INTERNAL_BASE: `http://127.0.0.1:${apiPort}`,
      NUXT_PUBLIC_UMAMI_SCRIPT_URL: '',
      NUXT_PUBLIC_UMAMI_WEBSITE_ID: ''
    },
    stdio: ['ignore', 'pipe', 'pipe']
  })
  web.stdout?.on('data', (chunk: Buffer) => (webLog += chunk.toString()))
  web.stderr?.on('data', (chunk: Buffer) => (webLog += chunk.toString()))
  await waitUntilUp(`${base}/robots.txt`, Date.now() + 20_000)
}, 30_000)

afterAll(async () => {
  if (web && web.exitCode === null) {
    const exited = new Promise(done => web.once('exit', done))
    web.kill('SIGTERM')
    await exited
  }
  await new Promise(done => (api ? api.close(done) : done(undefined)))
})

// --- helpers ----------------------------------------------------------------

async function page(path: string) {
  const response = await fetch(`${base}${path}`, { redirect: 'manual' })
  const html = await response.text()
  return { response, html }
}

function decode(value: string): string {
  return value
    .replace(/&quot;/g, '"').replace(/&#39;/g, '\'').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&')
}

function titleOf(html: string): string | undefined {
  // The first <title> is the document's; the region map draws SVG titles in the body.
  const match = /<title>([^<]*)<\/title>/.exec(html)
  return match ? decode(match[1]!) : undefined
}

function metaOf(html: string, attribute: 'name' | 'property', key: string): string[] {
  const pattern = new RegExp(`<meta ${attribute}="${key}" content="([^"]*)"`, 'g')
  return [...html.matchAll(pattern)].map(match => decode(match[1]!))
}

function canonicalOf(html: string): string[] {
  return [...html.matchAll(/<link rel="canonical" href="([^"]*)"/g)].map(match => decode(match[1]!))
}

// --- the pages --------------------------------------------------------------

const cases = [
  { name: 'story', path: `/de/story/${story.slug}`, title: story.title, description: story.summary, missing: '/de/story/gibt-es-nicht' },
  { name: 'outlet', path: `/de/outlet/${outlet.slug}`, title: outlet.name, description: 'Eine erfundene Tageszeitung, die nur in diesem Test erscheint.', missing: '/de/outlet/gibt-es-nicht' },
  { name: 'publisher', path: `/de/publisher/${publisher.slug}`, title: publisher.name, description: 'Fixture Medien AG gibt die Fixture Zeitung heraus. Der Satz steht nur im Test.', missing: '/de/publisher/gibt-es-nicht' },
  { name: 'front page', path: '/de', title: 'Aktuelle Storys', description: undefined, missing: undefined },
  {
    name: 'archive',
    path: '/de/archiv',
    title: 'Archiv',
    description: 'Alle 3 Storys seit dem 30. November 2026, Tag für Tag. Zu jeder steht, welche Schweizer Redaktionen darüber berichtet haben.',
    missing: undefined
  },
  {
    name: 'archive month',
    path: '/de/archiv/2026/12',
    title: 'Archiv: Dezember 2026',
    description: '2 Storys an 2 Tagen im Dezember 2026. Zu jeder steht, welche Schweizer Redaktionen darüber berichtet haben.',
    // November has stories, May none.
    missing: '/de/archiv/2026/05'
  },
  {
    name: 'archive day',
    path: '/de/archiv/2026/12/01',
    title: 'Archiv: 1. Dezember 2026',
    description: '1 Story vom Dienstag, 1. Dezember 2026, mit den Schweizer Redaktionen, die darüber berichtet haben.',
    // A real day inside the archive's span on which nothing began.
    missing: '/de/archiv/2026/12/02'
  },
  { name: 'AI', path: '/de/ai', title: de.ai.title, description: de.ai.subtitleDecisions, missing: undefined },
  // The page the welcome film lives on; it needs nothing from the API to render.
  { name: 'about', path: '/de/about', title: de.about.title, description: de.about.intro, missing: undefined }
] as const

describe.each(cases)('the built $name page', ({ path, title, description, missing }) => {
  it('renders its own head, never a placeholder', async () => {
    const { response, html } = await page(path)
    expect(response.status, webLog).toBe(200)

    const documentTitle = titleOf(html)
    expect(documentTitle).toBe(`${title} · unbubble`)
    for (const loading of LOADING) expect(html).not.toContain(loading)

    const [metaDescription, ...extra] = metaOf(html, 'name', 'description')
    expect(extra).toEqual([])
    expect(metaDescription).toBeTruthy()
    if (description) expect(metaDescription).toBe(description)

    if (path !== '/de') expect(metaOf(html, 'property', 'og:title')).toEqual([title])
  })

  it('names its absolute, slashless address as canonical', async () => {
    const { html } = await page(path)
    expect(canonicalOf(html)).toEqual([`${ORIGIN}${path}`])
    expect(metaOf(html, 'property', 'og:url')).toEqual([`${ORIGIN}${path}`])
  })

  it('redirects the trailing-slash form permanently, query kept', async () => {
    const { response } = await page(`${path}/?from=smoke`)
    expect(response.status).toBe(301)
    expect(response.headers.get('location')).toBe(`${path}?from=smoke`)
  })

  it('varies on Accept, served fresh and from the cache', async () => {
    for (let attempt = 0; attempt < 2; attempt++) {
      const { response } = await page(path)
      expect(response.headers.get('vary')).toMatch(/\bAccept\b/i)
    }
  })

  it('points its Markdown twin back at the HTML page', async () => {
    const { response, html } = await page(`${path}.md`)
    expect(response.status, html).toBe(200)
    expect(response.headers.get('content-type')).toContain('text/markdown')
    expect(response.headers.get('link')).toBe(`<${ORIGIN}${path}>; rel="canonical"`)
  })

  it.skipIf(!missing)('answers an unknown slug with 404', async () => {
    const { response } = await page(missing!)
    expect(response.status).toBe(404)
  })
})

describe('page descriptions', () => {
  it('differ from page to page', async () => {
    const descriptions = await Promise.all(cases.map(async ({ path }) => metaOf((await page(path)).html, 'name', 'description')[0]))
    expect(new Set(descriptions).size).toBe(cases.length)
  })
})

// --- the archive ------------------------------------------------------------

function hrefsOf(html: string): string[] {
  return [...html.matchAll(/<a [^>]*href="([^"]*)"/g)].map(match => decode(match[1]!))
}

function jsonLdOf(html: string): { '@type'?: string, 'itemListElement'?: { name: string, item: string }[] }[] {
  return [...html.matchAll(/<script type="application\/ld\+json"[^>]*>([^<]*)<\/script>/g)].map(match => JSON.parse(match[1]!))
}

describe('the archive', () => {
  it('links the overview to its months and days with stories, and nothing else', async () => {
    const hrefs = hrefsOf((await page('/de/archiv')).html)
    for (const path of ['/de/archiv/2026/12', '/de/archiv/2026/11', '/de/archiv/2026/12/01', '/de/archiv/2026/12/10', '/de/archiv/2026/11/30']) {
      expect(hrefs).toContain(path)
    }
    expect(hrefs).not.toContain('/de/archiv/2026/12/02')
  })

  it('links a day to its stories and to the nearest days with stories either side', async () => {
    const hrefs = hrefsOf((await page('/de/archiv/2026/12/01')).html)
    expect(hrefs).toContain(`/de/story/${story.slug}`)
    expect(hrefs).toContain('/de/archiv/2026/11/30')
    expect(hrefs).toContain('/de/archiv/2026/12/10')
    expect(hrefs).toContain('/de/archiv/2026/12')
  })

  it('links a month to its neighbour and to each of its days', async () => {
    const hrefs = hrefsOf((await page('/de/archiv/2026/12')).html)
    expect(hrefs).toEqual(expect.arrayContaining(['/de/archiv/2026/11', '/de/archiv/2026/12/01', '/de/archiv/2026/12/10']))
  })

  it('links a story to the day the API files it under', async () => {
    expect(hrefsOf((await page(`/de/story/${story.slug}`)).html)).toContain('/de/archiv/2026/12/01')
  })

  it('links to the archive from the front page and the footer', async () => {
    expect(hrefsOf((await page('/de')).html).filter(href => href === '/de/archiv').length).toBeGreaterThanOrEqual(2)
  })

  it('states the path of a month and a day as a BreadcrumbList', async () => {
    const [day] = jsonLdOf((await page('/de/archiv/2026/12/01')).html)
    expect(day?.['@type']).toBe('BreadcrumbList')
    expect(day?.itemListElement?.map(step => step.item)).toEqual([
      `${ORIGIN}/de/archiv`, `${ORIGIN}/de/archiv/2026/12`, `${ORIGIN}/de/archiv/2026/12/01`
    ])
    const [month] = jsonLdOf((await page('/fr/archiv/2026/12')).html)
    expect(month?.itemListElement?.map(step => step.name)).toEqual(['Archives', 'Décembre 2026'])
  })

  it.each(['fr', 'it'])('names its own %s address as canonical and the other two as alternates', async (locale) => {
    const { response, html } = await page(`/${locale}/archiv/2026/12/01`)
    expect(response.status).toBe(200)
    expect(canonicalOf(html)).toEqual([`${ORIGIN}/${locale}/archiv/2026/12/01`])
    for (const other of ['de-CH', 'fr-CH', 'it-CH']) {
      expect(html).toContain(`hreflang="${other}" href="${ORIGIN}/${other.slice(0, 2)}/archiv/2026/12/01"`)
    }
  })

  // The fixture's 1 December and November each hold one story, on one day.
  it.each([
    ['/de/archiv/2026/12/01', '1 Story vom Dienstag, 1. Dezember 2026, mit den Schweizer Redaktionen, die darüber berichtet haben.', '1 Story.'],
    ['/fr/archiv/2026/12/01', '1 sujet du mardi, 1 décembre 2026, avec les rédactions suisses qui en ont parlé.', '1 sujet.'],
    ['/it/archiv/2026/12/01', '1 storia di martedì, 1 dicembre 2026, con le redazioni svizzere che ne hanno parlato.', '1 storia.'],
    ['/de/archiv/2026/11', '1 Story an 1 Tag im November 2026, mit den Schweizer Redaktionen, die darüber berichtet haben.', '1 Story an 1 Tag'],
    ['/fr/archiv/2026/11', '1 sujet sur 1 jour en novembre 2026, avec les rédactions suisses qui en ont parlé.', '1 sujet sur 1 jour'],
    ['/it/archiv/2026/11', '1 storia in 1 giorno a novembre 2026, con le redazioni svizzere che ne hanno parlato.', '1 storia in 1 giorno']
  ])('speaks of a single story in the singular on %s', async (path, description, lede) => {
    const { html } = await page(path)
    expect(metaOf(html, 'name', 'description')).toEqual([description])
    expect(html).toMatch(new RegExp(`>\\s*${lede.replace('.', '\\.')}\\s*<`))
    const markdown = await (await page(`${path}.md`)).html
    expect(markdown).toContain(`> ${lede} ·`)
  })

  it.each([
    ['a day without zero padding', '/de/archiv/2026/12/1'],
    ['a month without zero padding', '/de/archiv/2026/1'],
    ['a day that does not exist', '/de/archiv/2026/02/30'],
    ['a thirteenth month', '/de/archiv/2026/13'],
    ['a year on its own', '/de/archiv/2026'],
    ['a day in the future', '/de/archiv/2027/01/05'],
    ['the Markdown of an empty day', '/de/archiv/2026/12/02.md'],
    ['the Markdown of an impossible day', '/de/archiv/2026/02/30.md'],
    ['the Markdown of an empty month', '/de/archiv/2026/05.md']
  ])('answers %s with 404', async (_, path) => {
    const { response } = await page(path)
    expect(response.status).toBe(404)
  })
})
