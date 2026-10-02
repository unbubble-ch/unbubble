import { createSharedComposable, useLocalStorage, useMounted } from '@vueuse/core'

/**
 * What this reader has already read, remembered in their own browser.
 *
 * Two kinds of mark: an **article** is read when the reader clicks out to it
 * (the outbound link is the product's one conversion, so it is also the one
 * honest signal), and a **story** is seen when its page is opened. Both live in
 * `localStorage` only -- no account, no server, the list never leaves the
 * device. The anonymous outbound count (useAnalytics) names the newsroom, never
 * the article, so it cannot rebuild this list (decision 0019). Clearing site
 * data clears them.
 *
 * The state starts empty on both server and client and is filled from storage
 * after mount, so server-rendered HTML never depends on it and hydration stays
 * deterministic; the marks fade in a tick after the page does.
 *
 * Kept small on purpose: entries older than ninety days are dropped on read,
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

const empty = (): Marks => ({ articles: {}, stories: {} })

function prune(map: Record<string, number>): Record<string, number> {
  const cutoff = Date.now() - MAX_AGE_MS
  const kept = Object.entries(map).filter(([, at]) => at > cutoff)
  kept.sort((a, b) => b[1] - a[1])
  return Object.fromEntries(kept.slice(0, CAP))
}

/**
 * Pruning lives in the serializer because that is the one place a stored value
 * is turned back into state, which is exactly where the ninety-day cutoff and
 * the cap should apply. A corrupt or foreign value in our key is treated as a
 * first visit rather than an error: nothing here is worth a broken page.
 */
const serializer = {
  read(raw: string): Marks {
    try {
      const parsed = JSON.parse(raw) as Partial<Marks>
      return {
        articles: prune(parsed.articles ?? {}),
        stories: prune(parsed.stories ?? {})
      }
    } catch {
      return empty()
    }
  },
  write(value: Marks): string {
    return JSON.stringify(value)
  }
}

/**
 * One shared ref for the whole page.
 *
 * Eight components read these marks on a single story page, and independent
 * `useLocalStorage` calls would *not* stay in step: the browser's `storage`
 * event fires in other documents, never in the one that wrote, so each copy
 * would keep its own stale view. `createSharedComposable` ref-counts a single
 * instance instead, and on the server it returns the plain composable, so each
 * request still gets its own empty state and nothing leaks between them.
 *
 * `initOnMounted` defers the first read to mount, which is what keeps the
 * server's "nothing read" markup and the browser's first paint identical.
 * Note that it binds its hook to whichever component calls this first -- `app.vue`
 * calls it at the root, so that is the root component and the timing is
 * deterministic rather than dependent on which tile rendered first.
 */
const useMarks = createSharedComposable(() =>
  useLocalStorage<Marks>(KEY, empty(), {
    initOnMounted: true,
    // Nothing is stored until the reader actually reads something: an empty
    // store should not create a key in every visitor's browser.
    writeDefaults: false,
    /**
     * Synchronous writes, and this one is load-bearing rather than a
     * preference.
     *
     * The story page marks itself read in its own `onMounted`, and Vue mounts
     * children before parents, so that fires *before* the root's deferred
     * first read. With the default `'pre'` flush the mark is still sitting in
     * a pending watcher when that read runs, the read finds an empty key and
     * assigns the default over it, and the visit is forgotten -- measured, not
     * theorised: `stories` came back `{}` on every story page.
     *
     * Writing synchronously means the read finds the mark already in storage
     * and keeps it, which is exactly why the hand-rolled version this replaced
     * called `localStorage.setItem` inline.
     */
    flush: 'sync',
    serializer
  })
)

export function useReadMarks() {
  const marks = useMarks()
  /**
   * Each caller reports nothing read until it has itself mounted, so its
   * first render always matches the server's, which cannot know the marks.
   * The shared store filling after the root mounts covers components that
   * hydrate with the page, but not one hydrated later (the front page
   * hydrates its tiles as they near the viewport): it would hydrate with the
   * marks already loaded, its class would disagree with the server's markup,
   * and a production build keeps the server's class without patching it, so
   * the tile would never turn grey. A component that mounts after the marks
   * are in still shows them before the browser paints.
   */
  const mounted = useMounted()

  function markArticle(id: string) {
    if (!id) return
    marks.value = { ...marks.value, articles: { ...marks.value.articles, [id]: Date.now() } }
  }

  function markStory(slug: string) {
    if (!slug) return
    marks.value = { ...marks.value, stories: { ...marks.value.stories, [slug]: Date.now() } }
  }

  const isArticleRead = (id: string | undefined | null) => Boolean(mounted.value && id && marks.value.articles[id])
  const isStorySeen = (slug: string | undefined | null) => Boolean(mounted.value && slug && marks.value.stories[slug])

  return { markArticle, markStory, isArticleRead, isStorySeen }
}
