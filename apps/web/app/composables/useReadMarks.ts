/**
 * What this reader has already read, remembered in their own browser.
 *
 * Two kinds of mark: an **article** is read when the reader clicks out to it
 * (the outbound link is the product's one conversion, so it is also the one
 * honest signal), and a **story** is seen when its page is opened. Both live in
 * `localStorage` only -- no account, no server, nothing leaves the device
 * (CLAUDE.md 8.3: minimal or no analytics). Clearing site data clears them.
 *
 * The state starts empty on both server and client and is filled from storage
 * after mount, so server-rendered HTML never depends on it and hydration stays
 * deterministic; the marks fade in a tick after the page does.
 *
 * Kept small on purpose: entries older than ninety days are dropped on load,
 * and the store is capped, so a heavy reader's browser is not asked to hold
 * years of ids.
 */
const KEY = 'unbubble_read'
const MAX_AGE_MS = 90 * 24 * 60 * 60 * 1000
const CAP = 3000

interface Marks {
  articles: Record<string, number>
  stories: Record<string, number>
}

export function useReadMarks() {
  const marks = useState<Marks>('read-marks', () => ({ articles: {}, stories: {} }))
  const hydrated = useState<boolean>('read-marks-hydrated', () => false)

  function prune(map: Record<string, number>): Record<string, number> {
    const cutoff = Date.now() - MAX_AGE_MS
    const kept = Object.entries(map).filter(([, at]) => at > cutoff)
    kept.sort((a, b) => b[1] - a[1])
    return Object.fromEntries(kept.slice(0, CAP))
  }

  function load() {
    if (!import.meta.client || hydrated.value) return
    try {
      const raw = window.localStorage.getItem(KEY)
      if (raw) {
        const parsed = JSON.parse(raw) as Partial<Marks>
        marks.value = {
          articles: prune(parsed.articles ?? {}),
          stories: prune(parsed.stories ?? {})
        }
      }
    } catch {
      // Storage unavailable or corrupt: behave as a first visit.
    }
    hydrated.value = true
  }

  function save() {
    if (!import.meta.client) return
    try {
      window.localStorage.setItem(KEY, JSON.stringify(marks.value))
    } catch {
      // Quota or private mode: the marks simply do not persist this session.
    }
  }

  function markArticle(id: string) {
    if (!id) return
    marks.value = { ...marks.value, articles: { ...marks.value.articles, [id]: Date.now() } }
    save()
  }

  function markStory(slug: string) {
    if (!slug) return
    marks.value = { ...marks.value, stories: { ...marks.value.stories, [slug]: Date.now() } }
    save()
  }

  const isArticleRead = (id: string | undefined | null) => Boolean(id && marks.value.articles[id])
  const isStorySeen = (slug: string | undefined | null) => Boolean(slug && marks.value.stories[slug])

  return { load, markArticle, markStory, isArticleRead, isStorySeen, hydrated }
}
