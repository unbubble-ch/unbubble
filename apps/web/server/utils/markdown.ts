import type { OutletRead, StoryDetail, StorySummary } from '~/client'

/**
 * The site as Markdown, for readers that are not browsers.
 *
 * A language-model agent asking for a story page wants the comparison, the
 * per-newsroom readings and the links -- not a hydrated Nuxt document. So
 * every story and each front page exist as Markdown too, reachable three
 * ways: `/llms.txt` (the index), a `.md` suffix on the page URL, and content
 * negotiation (`Accept: text/markdown`) on the page URL itself.
 *
 * The same display rules apply as to the HTML (CLAUDE.md 2.2): headline,
 * teaser, link, our synthesis. No article text, ever.
 */

type Locale = 'de' | 'fr' | 'it'

const LABELS: Record<Locale, Record<string, string>> = {
  de: {
    site: 'unbubble – Wie Schweizer Redaktionen dasselbe Thema rahmen',
    facts: 'Worum es geht',
    insight: 'Was auffällt',
    perspectives: 'Perspektiven der Redaktionen',
    blind: 'Was fehlt',
    sources: 'Die Artikel',
    commentary: 'Kommentare zum Thema',
    coverage: 'Berichterstattung',
    articles: 'Artikel',
    newsrooms: 'Redaktionen',
    regions: 'Sprachregionen',
    de: 'Deutschschweiz',
    fr: 'Romandie',
    it: 'Svizzera italiana',
    left: 'links eingestuft',
    centre: 'Mitte',
    right: 'rechts eingestuft',
    unrated: 'nicht eingestuft',
    paywalled: 'Bezahlartikel',
    limited: 'Begrenzte Grundlage: öffentlich sichtbare Vorschau oder gekürzter Text',
    opinion: 'Meinung',
    noVerdict: 'unbubble beurteilt nicht, wer recht hat; es beschreibt, wie unterschiedlich berichtet wird. Politische Einstufungen stammen aus der fög-Studie (Universität Zürich) und sind mit Quelle auf der Seite jedes Titels belegt.',
    stories: 'Aktuelle Storys',
    methodology: 'Methodik',
    imprint: 'Impressum',
    outlets: 'Unsere Quellen'
  },
  fr: {
    site: 'unbubble – Comment les rédactions suisses cadrent le même sujet',
    facts: 'De quoi il s\'agit',
    insight: 'Ce qui ressort',
    perspectives: 'Perspectives des rédactions',
    blind: 'Ce qui manque',
    sources: 'Les articles',
    commentary: 'Commentaires sur le sujet',
    coverage: 'Couverture',
    articles: 'articles',
    newsrooms: 'rédactions',
    regions: 'Régions linguistiques',
    de: 'Suisse alémanique',
    fr: 'Romandie',
    it: 'Suisse italienne',
    left: 'classé à gauche',
    centre: 'centre',
    right: 'classé à droite',
    unrated: 'non classé',
    paywalled: 'payant',
    limited: 'Base limitée: aperçu public ou texte tronqué',
    opinion: 'opinion',
    noVerdict: 'unbubble ne juge pas qui a raison; il décrit les différences de traitement. Les positionnements politiques proviennent de l\'étude du fög (Université de Zurich) et sont sourcés sur la page de chaque titre.',
    stories: 'Sujets actuels',
    methodology: 'Méthodologie',
    imprint: 'Impressum',
    outlets: 'Nos sources'
  },
  it: {
    site: 'unbubble – Come le redazioni svizzere inquadrano lo stesso tema',
    facts: 'Di cosa si tratta',
    insight: 'Cosa emerge',
    perspectives: 'Prospettive delle redazioni',
    blind: 'Cosa manca',
    sources: 'Gli articoli',
    commentary: 'Commenti sul tema',
    coverage: 'Copertura',
    articles: 'articoli',
    newsrooms: 'redazioni',
    regions: 'Regioni linguistiche',
    de: 'Svizzera tedesca',
    fr: 'Romandia',
    it: 'Svizzera italiana',
    left: 'classificato a sinistra',
    centre: 'centro',
    right: 'classificato a destra',
    unrated: 'non classificato',
    paywalled: 'a pagamento',
    limited: 'Base limitata: anteprima pubblica o testo troncato',
    opinion: 'opinione',
    noVerdict: 'unbubble non giudica chi ha ragione; descrive come la copertura differisce. Le classificazioni politiche provengono dallo studio fög (Università di Zurigo) e sono documentate con fonte sulla pagina di ogni testata.',
    stories: 'Storie attuali',
    methodology: 'Metodologia',
    imprint: 'Impressum',
    outlets: 'Le nostre fonti'
  }
}

export function isMarkdownLocale(value: unknown): value is Locale {
  return value === 'de' || value === 'fr' || value === 'it'
}

function sideOf(outlet: OutletRead): 'left' | 'centre' | 'right' | 'unrated' {
  const rating = outlet.ratings?.find(r => r.dimension === 'left_right')
  if (rating?.value != null) {
    if (rating.value <= (outlet.lean_left_max ?? -15)) return 'left'
    if (rating.value >= (outlet.lean_right_min ?? 15)) return 'right'
    return 'centre'
  }
  if (rating?.side === 'left' || rating?.side === 'right' || rating?.side === 'centre') return rating.side
  return 'unrated'
}

function date(value: string | null | undefined): string {
  return value ? value.slice(0, 10) : ''
}

export function storyMarkdown(story: StoryDetail, locale: Locale, site: string): string {
  const L = LABELS[locale]!
  const url = `${site}/${locale}/story/${story.slug}`
  const out: string[] = []
  out.push(`# ${story.title}`, '')
  out.push(`> ${story.article_count} ${L.articles} · ${story.newsroom_count} ${L.newsrooms} · ${date(story.first_published_at)} · ${url}`, '')
  const bySlug = new Map((story.outlets ?? []).map(o => [o.slug, o]))

  const s = story.synthesis
  if (s?.shared_facts) out.push(`## ${L.facts}`, '', s.shared_facts, '')
  if (s?.insight) out.push(`## ${L.insight}`, '', s.insight, '')
  if (s?.perspectives?.length) {
    out.push(`## ${L.perspectives}`, '')
    for (const p of s.perspectives) {
      const outlet = bySlug.get(p.outlet_slug)
      const name = outlet?.name ?? p.outlet_slug
      const side = (outlet ? L[sideOf(outlet)] : L.unrated) ?? ''
      out.push(`### ${name} (${side})`, '', p.text, '')
      if (p.evidence_scope && p.evidence_scope !== 'full_text') out.push(`*${L.limited}*`, '')
      if (p.quote) out.push(`> ${p.quote}`, '')
    }
  }
  if (s?.blind_spots) out.push(`## ${L.blind}`, '', s.blind_spots, '')

  const coverage = story.coverage
  if (coverage) {
    out.push(`## ${L.coverage}`, '')
    out.push(`- ${L.left}: ${coverage.left?.newsrooms ?? 0} · ${L.centre}: ${coverage.centre?.newsrooms ?? 0} · ${L.right}: ${coverage.right?.newsrooms ?? 0} · ${L.unrated}: ${coverage.unrated?.newsrooms ?? 0}`)
    const regions = (['de', 'fr', 'it'] as const)
      .map(code => `${L[code]} ${coverage.by_language?.[code] ?? 0}/${coverage.newsrooms_tracked?.[code] ?? 0}`)
      .join(' · ')
    out.push(`- ${L.regions}: ${regions}`, '')
  }

  out.push(`## ${L.sources}`, '')
  for (const source of story.sources ?? []) {
    const outlet = source.outlet
    for (const article of [source.article, ...(source.more_from_newsroom ?? [])]) {
      if (!article) continue
      const flags = [article.paywalled ? L.paywalled : null, article.is_opinion ? L.opinion : null].filter(Boolean).join(', ')
      const title = article.title_translated && article.title_translated !== article.title
        ? `${article.title_translated} — *${article.title}*`
        : article.title
      out.push(`- **${outlet.name}** (${L[sideOf(outlet)] ?? ''}, ${L[outlet.language as Locale] ?? outlet.language}${flags ? `, ${flags}` : ''}) · ${date(article.published_at)}: [${title}](${article.url})`)
      if (article.teaser) out.push(`  ${article.teaser}`)
    }
  }
  if (story.commentary?.length) {
    out.push('', `## ${L.commentary}`, '')
    for (const link of story.commentary) {
      if (!link.article) continue
      out.push(`- **${link.outlet.name}** · ${date(link.article.published_at)}: [${link.article.title}](${link.article.url})`)
    }
  }
  out.push('', '---', '', L.noVerdict ?? '', '')
  return out.join('\n')
}

export function homeMarkdown(stories: StorySummary[], locale: Locale, site: string): string {
  const L = LABELS[locale]!
  const out: string[] = [`# ${L.site}`, '']
  out.push(`> ${site}/${locale} · [${L.methodology}](${site}/${locale}/methodik) · [${L.outlets}](${site}/${locale}/outlet) · [${L.imprint}](${site}/${locale}/impressum)`, '')
  out.push(`## ${L.stories}`, '')
  for (const story of stories) {
    out.push(`- [${story.title}](${site}/${locale}/story/${story.slug}.md) — ${story.newsroom_count} ${L.newsrooms}, ${date(story.first_published_at)}`)
    if (story.summary) out.push(`  ${story.summary}`)
  }
  out.push('', '---', '', L.noVerdict ?? '', '')
  return out.join('\n')
}

export function llmsTxt(stories: StorySummary[], site: string): string {
  const out: string[] = []
  out.push('# unbubble', '')
  out.push('> Swiss news perspective platform. unbubble ingests articles from a hand-selected set of Swiss news outlets across the German-, French- and Italian-speaking regions, groups articles about the same event into stories, and publishes a trilingual, validated comparison of how the newsrooms frame it. It never republishes article text; every story links out to the originals. Political positions are the fög study\'s (University of Zurich), cited per title; unbubble renders no verdict.', '')
  out.push('Every page is available as Markdown: append `.md` to a story URL, or request the page with `Accept: text/markdown`.', '')
  out.push('## Site', '')
  for (const locale of ['de', 'fr', 'it'] as const) {
    out.push(`- [Front page (${locale})](${site}/${locale}.md): today's stories with newsroom counts`)
  }
  out.push(`- [Methodology (de, full paper)](${site}/de/methodik): every threshold and model, read live from the running system`)
  out.push(`- [Sources](${site}/de/outlet): every title read, with its measured position`)
  out.push(`- [Imprint, privacy, crawler policy](${site}/de/impressum)`)
  out.push(`- [Sitemap](${site}/sitemap.xml)`, '')
  out.push('## Recent stories (German; swap `/de/` for `/fr/` or `/it/`)', '')
  for (const story of stories) {
    out.push(`- [${story.title}](${site}/de/story/${story.slug}.md): ${story.newsroom_count} newsrooms, ${date(story.first_published_at)}`)
  }
  out.push('')
  return out.join('\n')
}
