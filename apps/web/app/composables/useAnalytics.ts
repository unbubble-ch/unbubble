import type { Ref, WatchSource } from 'vue'
import type { OutletRead, StoryDetail } from '~/client'
import { outletZone, type OutletZone } from '#shared/domain/spectrum'

/**
 * Every event the site sends to Umami, with every property it may carry.
 *
 * This map is the whole vocabulary: `track()` accepts nothing that is not in
 * it, so what the privacy notice promises and what the browser sends cannot
 * drift apart without a type error. docs/analytics.md explains each event and
 * the questions it answers; decision 0019 records why there are events at all.
 *
 * What is deliberately absent: article ids (the reading history stays in the
 * reader's own browser, see useReadMarks), free text of any kind, exact
 * timestamps, and anything that would let two visits be joined. Numbers that
 * could single a reader out are bucketed.
 */
export interface AnalyticsEvents {
  /** A front-page block reached the upper two thirds of the viewport. */
  'front-section-seen': { section: string, rank: number }
  /** A story-page block reached the upper two thirds of the viewport. */
  'story-section-seen': { section: string, rank: number }
  /** A story opened from a front-page block, and from which one. */
  'story-open': { section: string, rank: number }
  /** A story page stayed visible long enough to have been read, not bounced. */
  'story-engaged': { kind: string, newsrooms: number, age: AgeBucket }
  /** The product's one conversion: a reader sent on to a newsroom. */
  'outbound': {
    outlet: string
    outlet_lang: string
    article_lang: string
    site_lang: string
    /** Whether the reader left their own language region to read it. */
    cross_language: boolean
    zone: OutletZone
    placement: OutboundPlacement
    paywalled?: boolean
    opinion?: boolean
    story?: string
  }
  'language-switch': { from: string, to: string }
  'lens-change': { lens: string }
  'source-filter': { action: 'ownership' | 'quality' | 'unrated' | 'reset', value?: string }
  'share': { method: 'native' | 'copy' }
}

/** Where on the page an outbound link sat. */
export type OutboundPlacement = 'lead' | 'more' | 'copy' | 'rerun' | 'insight' | 'photo-credit'

export type AgeBucket = '<6h' | '6-24h' | '1-3d' | '>3d' | 'unknown'

type Payload = Record<string, string | number | boolean>

declare global {
  interface Window {
    umami?: { track: (name: string, data?: Payload) => void }
  }
}

/**
 * Events fired before the deferred tracker has loaded wait here.
 *
 * The first front-page block is on screen at mount, which can come before
 * Umami's script has run. Dropping that event would make every funnel that
 * starts on the front page undercount its own first step. Ten seconds is the
 * patience: past that the script was blocked or failed, which a reader must
 * never notice, and which shows as missing traffic on the dashboard instead.
 */
const pending: [string, Payload][] = []
let flushTimer: ReturnType<typeof setInterval> | null = null

function flush() {
  if (!window.umami) return false
  for (const [name, data] of pending.splice(0)) window.umami.track(name, data)
  return true
}

function clean(data: object): Payload {
  return Object.fromEntries(Object.entries(data).filter(([, v]) => v !== undefined && v !== null)) as Payload
}

export function track<E extends keyof AnalyticsEvents>(name: E, data: AnalyticsEvents[E]) {
  if (import.meta.server) return
  const payload = clean(data)
  if (import.meta.dev) console.debug('[analytics]', name, payload)
  if (window.umami) {
    window.umami.track(name, payload)
    return
  }
  pending.push([name, payload])
  if (flushTimer) return
  const started = Date.now()
  flushTimer = setInterval(() => {
    if (flush() || Date.now() - started > 10_000) {
      clearInterval(flushTimer!)
      flushTimer = null
      pending.length = 0
    }
  }, 250)
}

/** The outbound event's properties, derived from the outlet in one place. */
export function outboundPayload(
  outlet: OutletRead,
  placement: OutboundPlacement,
  siteLang: string,
  article?: { language?: string | null, paywalled?: boolean | null, is_opinion?: boolean | null },
  story?: string
): AnalyticsEvents['outbound'] {
  const articleLang = article?.language ?? outlet.language
  return {
    outlet: outlet.slug,
    outlet_lang: outlet.language,
    article_lang: articleLang,
    site_lang: siteLang,
    cross_language: articleLang !== siteLang,
    zone: outletZone(outlet),
    placement,
    paywalled: article?.paywalled ?? undefined,
    opinion: article?.is_opinion ?? undefined,
    story
  }
}

export function ageBucket(iso: string | null | undefined, now = Date.now()): AgeBucket {
  if (!iso) return 'unknown'
  const hours = (now - new Date(iso).getTime()) / 3_600_000
  if (Number.isNaN(hours)) return 'unknown'
  if (hours < 6) return '<6h'
  if (hours < 24) return '6-24h'
  if (hours < 72) return '1-3d'
  return '>3d'
}

/**
 * Reports each `[data-section]` block once per page view, when it first
 * reaches the upper two thirds of the viewport.
 *
 * "Reached", not "fully visible": the source list is taller than any phone
 * screen, so a ratio threshold would never fire for it. The bottom third is
 * excluded so that a block merely peeking in at the fold does not count as
 * scrolled to. `rank` is the block's position on the page, so drop-off can be
 * read in order without knowing the section keys.
 *
 * `rescan` re-reads the page when its content can change without a new route:
 * the front page's blocks arrive with its query, the story page's with its
 * story. A new route re-arms every block, since that is a new page view.
 */
export function useSectionsSeen(
  event: 'front-section-seen' | 'story-section-seen',
  root: Ref<HTMLElement | null>,
  rescan?: WatchSource
) {
  if (import.meta.server) return
  const route = useRoute()
  let seen = new Set<string>()
  let observer: IntersectionObserver | null = null

  function scan() {
    observer?.disconnect()
    if (!root.value) return
    const blocks = [...root.value.querySelectorAll<HTMLElement>('[data-section]')]
    observer = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue
        const el = entry.target as HTMLElement
        const section = el.dataset.section!
        observer?.unobserve(el)
        if (seen.has(section)) continue
        seen.add(section)
        track(event, { section, rank: blocks.indexOf(el) + 1 })
      }
    }, { rootMargin: '0px 0px -33% 0px' })
    for (const el of blocks) {
      if (!seen.has(el.dataset.section!)) observer.observe(el)
    }
  }

  onMounted(() => nextTick(scan))
  watch(() => route.path, () => {
    seen = new Set()
    nextTick(scan)
  })
  if (rescan) watch(rescan, () => nextTick(scan))
  onBeforeUnmount(() => observer?.disconnect())
}

/**
 * `story-engaged`, once per story view, after fifteen seconds with the tab
 * visible.
 *
 * A page view cannot tell a reader from a bounce; this can. Fifteen seconds is
 * roughly the shared-facts paragraph read once at an ordinary pace. It is a
 * convention, not a measurement, and docs/analytics.md says so.
 */
export function useStoryEngaged(story: Ref<StoryDetail | undefined | null>) {
  if (import.meta.server) return
  const THRESHOLD_S = 15
  let visible = 0
  let sentFor: string | null = null
  let timer: ReturnType<typeof setInterval> | null = null

  onMounted(() => {
    timer = setInterval(() => {
      const current = story.value
      if (!current || sentFor === current.slug || document.visibilityState !== 'visible') return
      visible += 1
      if (visible < THRESHOLD_S) return
      sentFor = current.slug
      track('story-engaged', {
        kind: current.kind ?? 'unknown',
        newsrooms: current.newsroom_count,
        age: ageBucket(current.active_at ?? current.first_published_at)
      })
    }, 1000)
  })
  watch(() => story.value?.slug, () => {
    visible = 0
  })
  onBeforeUnmount(() => {
    if (timer) clearInterval(timer)
  })
}

/**
 * `story-open` for any story link inside a `[data-section]` block, as one
 * delegated listener on the page root, so the six tile components do not each
 * need to know they are being counted.
 *
 * `rank` is the story's position within its block, counting distinct stories:
 * a tile links its headline and its picture to the same page, and those are
 * one story, not two.
 */
export function onStoryOpen(event: MouseEvent) {
  if (event.type === 'auxclick' && event.button !== 1) return
  const target = event.target as HTMLElement | null
  const link = target?.closest<HTMLAnchorElement>('a[href*="/story/"]')
  const block = link?.closest<HTMLElement>('[data-section]')
  if (!link || !block) return
  const path = new URL(link.href).pathname
  const stories = [...new Set(
    [...block.querySelectorAll<HTMLAnchorElement>('a[href*="/story/"]')].map(a => new URL(a.href).pathname)
  )]
  track('story-open', { section: block.dataset.section!, rank: stories.indexOf(path) + 1 })
}
