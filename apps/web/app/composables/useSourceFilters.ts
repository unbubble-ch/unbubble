import type { OutletRead, OwnershipType } from '~/client'

/**
 * Which kinds of newspaper this reader trusts, remembered in their browser.
 *
 * The premise is that "who owns this" is a fact a reader wants to act on, not
 * just read. Someone who does not trust a listed company answering to a share
 * price, or who wants to see only the cooperative and foundation-owned titles,
 * can say so once and have every story page honour it.
 *
 * Two rules make this a transparency feature rather than a bubble machine:
 *
 * 1. **Filtered sources are dimmed and moved to the bottom, never removed.**
 *    A product whose whole thesis is that you should see across your bubble
 *    cannot ship a control that hides sources outright. The reader always sees
 *    that a source exists, who owns it, and why their own filter pushed it
 *    down -- and one click gets them back.
 * 2. **Never a default.** An empty filter set means "everything", because the
 *    default feed shows the whole country (CLAUDE.md 8.1). unbubble does not
 *    pre-decide which owners are worth reading.
 *
 * Persistence is `localStorage` and nothing else: no account, no cookie, no
 * server-side record of a reader's politics. That is also the nDSG-simplest
 * thing to build, and it survives a reload, which is all it needs to do.
 */
const KEY = 'unbubble:sources:v1'

export type SourceFilters = {
  /** Ownership buckets to keep. Empty means no ownership filter at all. */
  ownership: OwnershipType[]
  /**
   * Lowest acceptable quality as a share of the measuring study's scale, or
   * null for no threshold. A share rather than a raw value, because two studies
   * with different ranges back the score (see `qualityShare`).
   */
  minQuality: number | null
  /**
   * Whether an outlet no study rated passes the quality threshold.
   *
   * Defaults to true, and the default is the point: SRF, RTS and RSI carry no
   * quality score, and silently failing them on a threshold would push the
   * public broadcasters to the bottom on a number nobody ever published about
   * them. A reader can choose to exclude the unrated; we do not choose it for
   * them.
   */
  allowUnrated: boolean
}

const EMPTY: SourceFilters = { ownership: [], minQuality: null, allowUnrated: true }

function read(): SourceFilters {
  if (import.meta.server) return { ...EMPTY }
  try {
    const raw = window.localStorage.getItem(KEY)
    if (!raw) return { ...EMPTY }
    const parsed = JSON.parse(raw) as Partial<SourceFilters>
    return {
      ownership: Array.isArray(parsed.ownership) ? parsed.ownership : [],
      minQuality: typeof parsed.minQuality === 'number' ? parsed.minQuality : null,
      allowUnrated: parsed.allowUnrated !== false
    }
  } catch {
    // A corrupt or foreign value in that key is not worth a broken page, and
    // "show everything" is the safe reading of an unreadable preference.
    return { ...EMPTY }
  }
}

export function useSourceFilters() {
  // `useState` so every component on the page shares one instance: the story
  // page reads it in two lenses and a sidebar, and three copies would drift.
  const filters = useState<SourceFilters>('source-filters', () => ({ ...EMPTY }))

  // Hydrated on the client only. Reading localStorage during SSR is impossible
  // and guessing would mean the server rendering one order and the browser
  // another, which is a hydration mismatch on the SEO-critical route.
  onMounted(() => {
    filters.value = read()
  })

  watch(filters, (value) => {
    if (import.meta.server) return
    try {
      window.localStorage.setItem(KEY, JSON.stringify(value))
    } catch {
      // Private mode, or a full quota. The filter still works for this visit.
    }
  }, { deep: true })

  const active = computed(() =>
    filters.value.ownership.length > 0
    || filters.value.minQuality !== null
    || !filters.value.allowUnrated
  )

  /**
   * Whether an outlet passes. False means dimmed and sorted last, not absent.
   *
   * An outlet whose ownership we have not researched passes an ownership
   * filter: excluding it would punish a gap in our data rather than a fact
   * about the publisher.
   */
  function passes(outlet: OutletRead): boolean {
    const chosen = filters.value.ownership
    const type = outlet.newsroom?.owner?.ownership_type
    if (chosen.length && type && !chosen.includes(type)) return false

    const threshold = filters.value.minQuality
    const share = qualityShare(qualityRating(outlet.ratings))
    if (share === null) return filters.value.allowUnrated
    if (threshold !== null && share < threshold) return false
    return true
  }

  function reset() {
    filters.value = { ...EMPTY }
  }

  function toggleOwnership(type: OwnershipType) {
    const chosen = new Set(filters.value.ownership)
    if (chosen.has(type)) chosen.delete(type)
    else chosen.add(type)
    filters.value = { ...filters.value, ownership: [...chosen] }
  }

  return { filters, active, passes, reset, toggleOwnership }
}
