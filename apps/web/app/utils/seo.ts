/**
 * Cut a description for a meta tag to roughly `max` characters, at the end of
 * a sentence where one falls close enough, else at a word boundary with an
 * ellipsis. Search engines show ~160 characters and social cards ~200; the
 * shared-facts paragraph a story page would otherwise emit runs to 600.
 */
export function clampDescription(text: string | null | undefined, max = 200): string | undefined {
  const value = text?.replace(/\s+/g, ' ').trim()
  if (!value) return undefined
  if (value.length <= max) return value
  const head = value.slice(0, max)
  const sentenceEnd = Math.max(head.lastIndexOf('. '), head.lastIndexOf('! '), head.lastIndexOf('? '))
  if (sentenceEnd >= max * 0.5) return head.slice(0, sentenceEnd + 1)
  const wordEnd = head.lastIndexOf(' ')
  return `${head.slice(0, wordEnd > 0 ? wordEnd : max).replace(/[,;:–-]$/, '')}…`
}

/**
 * Markdown from the seeds as the plain text a meta tag can carry: link text
 * without its target, no emphasis or heading marks. Enough for the prose the
 * seeds hold (outlet descriptions, publisher notes); not a Markdown parser.
 */
export function markdownToPlain(text: string | null | undefined): string | undefined {
  if (!text) return undefined
  return text
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/^\s{0,3}(?:#{1,6}|>|[-*+])\s+/gm, '')
    .replace(/(\*\*|__|\*|_|`)(\S(?:.*?\S)?)\1/g, '$2')
}

/**
 * A page's place in a hierarchy as schema.org states it, so a search result
 * can show «unbubble › Archiv › Dezember 2026» instead of the bare address.
 * Each step carries its absolute address, the page's own included.
 */
export function breadcrumbJsonLd(steps: { name: string, url: string }[]): object {
  return {
    '@context': 'https://schema.org',
    '@type': 'BreadcrumbList',
    'itemListElement': steps.map((step, index) => ({
      '@type': 'ListItem',
      'position': index + 1,
      'name': step.name,
      'item': step.url
    }))
  }
}
