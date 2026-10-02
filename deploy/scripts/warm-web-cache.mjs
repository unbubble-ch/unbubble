// Render the pages a reader reaches first, so the web container's render cache
// holds them before anyone asks.
//
// Nitro keeps the SWR cache for `/de`, `/fr`, `/it` and the story pages in
// process memory, so every release starts it empty. The first reader after a
// deploy then waited for a full server render: about 1.1 s for `/de` on
// production on 2026-10-02, against about 70 ms once cached.
//
// Runs inside the `web` container, piped to `node --input-type=module -` by
// deploy-release.sh, because the container holds nothing from the repository
// and the cache it fills belongs to that one process. Node's own fetch, no
// dependencies. Prints one line per page and exits non-zero when any page
// failed; the caller decides what a failure means for the release.
//
// Environment:
//   WARM_HOST     the public host name Caddy forwards (SITE_DOMAIN)
//   WARM_STORIES  story pages per language, newest first (default 10)
//   WARM_WEB      the server to warm (default http://localhost:3000)
//   NUXT_API_INTERNAL_BASE  set in the container by docker-compose.yml

// WARM_WEB exists so the script can be run against a local build.
const WEB = process.env.WARM_WEB || 'http://localhost:3000'
const API = process.env.NUXT_API_INTERNAL_BASE || 'http://api:8000'
const HOST = process.env.WARM_HOST || ''
const STORIES = Number.parseInt(process.env.WARM_STORIES || '10', 10)
const LANGUAGES = ['de', 'fr', 'it']
const TIMEOUT_MS = 30_000
// A few at a time: enough that 33 cold renders do not add half a minute to
// the release, few enough that the warm-up never competes with a reader who
// arrives during it on a box that also runs the pipeline.
const CONCURRENCY = 3

// The same headers Caddy's reverse_proxy sends. Nitro's cache key ignores
// request headers today, but a rule that ever `varies` on the host would key
// the entry by it, and a page warmed under `localhost` would then be one no
// reader is ever served.
const headers = { 'x-forwarded-proto': 'https', 'user-agent': 'unbubble-deploy-warmup' }
if (HOST) {
  headers.host = HOST
  headers['x-forwarded-host'] = HOST
}

async function timed(path) {
  const started = performance.now()
  try {
    const response = await fetch(WEB + path, { headers, signal: AbortSignal.timeout(TIMEOUT_MS) })
    // Read the body: Nitro stores the entry once the render has finished, not
    // when the status line goes out.
    const body = await response.arrayBuffer()
    const ms = Math.round(performance.now() - started)
    return { path, ok: response.ok, detail: `HTTP ${response.status}, ${body.byteLength} B, ${ms} ms` }
  } catch (error) {
    return { path, ok: false, detail: String(error?.cause?.code ?? error?.name ?? error) }
  }
}

async function newestSlugs() {
  // Slugs do not depend on the language, so one listing serves all three.
  const response = await fetch(`${API}/v1/stories?lang=de&limit=${STORIES}`, {
    signal: AbortSignal.timeout(TIMEOUT_MS)
  })
  if (!response.ok) throw new Error(`story list answered HTTP ${response.status}`)
  const page = await response.json()
  return page.items.map(item => item.slug)
}

async function inBatches(paths) {
  const results = []
  for (let i = 0; i < paths.length; i += CONCURRENCY) {
    results.push(...await Promise.all(paths.slice(i, i + CONCURRENCY).map(timed)))
  }
  return results
}

// `up -d` returns once the container has started, not once Node listens. A
// cheap route that is never cached answers as soon as the server does.
async function waitForServer() {
  for (let attempt = 0; attempt < 60; attempt++) {
    try {
      const response = await fetch(`${WEB}/robots.txt`, { headers, signal: AbortSignal.timeout(2000) })
      if (response.ok) return
    } catch {
      // Not listening yet; the deadline below is what reports it.
    }
    await new Promise(resolve => setTimeout(resolve, 1000))
  }
  console.log('   FAILED web did not answer /robots.txt within 60 s')
  process.exit(1)
}

await waitForServer()
const fronts = LANGUAGES.map(lang => `/${lang}`)
let slugs = []
let listingError = null
try {
  slugs = await newestSlugs()
} catch (error) {
  listingError = String(error?.message ?? error)
}
const stories = LANGUAGES.flatMap(lang => slugs.map(slug => `/${lang}/story/${slug}`))

const started = performance.now()
const results = await inBatches([...fronts, ...stories])
for (const result of results) {
  console.log(`   ${result.ok ? 'ok    ' : 'FAILED'} ${result.path}  ${result.detail}`)
}
const warmed = results.filter(result => result.ok).length
if (listingError) console.log(`   FAILED story list: ${listingError}`)
console.log(`   warmed ${warmed} of ${results.length} pages in ${Math.round(performance.now() - started)} ms`)
process.exit(warmed === results.length && !listingError ? 0 : 1)
