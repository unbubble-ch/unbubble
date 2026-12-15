import type { StoryCard, StoryDetail, StorySource } from '~/client'
import { outletZone } from '#shared/domain/spectrum'
import { LANGUAGES, type Locale } from '#shared/domain/locales'
import { memberArticles } from '#shared/domain/story'
import { REPO_URL } from '#shared/site'

/**
 * The site as Markdown, for readers that are not browsers.
 *
 * A language-model agent asking for a story page wants the comparison, the
 * per-newsroom readings and the links -- not a hydrated Nuxt document. So
 * every story and each front page exist as Markdown too, reachable three
 * ways: `/llms.txt` (the index), a `.md` suffix on the page URL, and content
 * negotiation (`Accept: text/markdown`) on the page URL itself.
 *
 * The same display rules apply as to the HTML (docs/legal.md 2.2): headline,
 * teaser, link, our synthesis. No article text, ever.
 */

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
    unmeasured: 'nicht eingestuft',
    paywalled: 'Bezahlartikel',
    limited: 'Begrenzte Grundlage: öffentlich sichtbare Vorschau oder gekürzter Text',
    opinion: 'Meinung',
    noVerdict: 'unbubble beurteilt nicht, wer recht hat; es beschreibt, wie unterschiedlich berichtet wird. Politische Einstufungen stammen aus der fög-Studie (Universität Zürich) und sind mit Quelle auf der Seite jedes Titels belegt.',
    stories: 'Aktuelle Storys',
    methodology: 'Methodik',
    ai: 'KI',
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
    unmeasured: 'non classé',
    paywalled: 'payant',
    limited: 'Base limitée: aperçu public ou texte tronqué',
    opinion: 'opinion',
    noVerdict: 'unbubble ne juge pas qui a raison; il décrit les différences de traitement. Les positionnements politiques proviennent de l\'étude du fög (Université de Zurich) et sont sourcés sur la page de chaque titre.',
    stories: 'Sujets actuels',
    methodology: 'Méthodologie',
    ai: 'IA',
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
    unmeasured: 'non classificato',
    paywalled: 'a pagamento',
    limited: 'Base limitata: anteprima pubblica o testo troncato',
    opinion: 'opinione',
    noVerdict: 'unbubble non giudica chi ha ragione; descrive come la copertura differisce. Le classificazioni politiche provengono dallo studio fög (Università di Zurigo) e sono documentate con fonte sulla pagina di ogni testata.',
    stories: 'Storie attuali',
    methodology: 'Metodologia',
    ai: 'IA',
    imprint: 'Impressum',
    outlets: 'Le nostre fonti'
  }
}

function date(value: string | null | undefined): string {
  return value ? value.slice(0, 10) : ''
}

type Labels = Record<string, string>

/** One heading per newsroom, with the side the study measured it on. */
function perspectiveLines(story: StoryDetail, L: Labels): string[] {
  const perspectives = story.synthesis?.perspectives ?? []
  if (!perspectives.length) return []
  const bySlug = new Map((story.outlets ?? []).map(o => [o.slug, o]))
  const out: string[] = [`## ${L.perspectives}`, '']
  for (const p of perspectives) {
    const outlet = bySlug.get(p.outlet_slug)
    const name = outlet?.name ?? p.outlet_slug
    const side = (outlet ? L[outletZone(outlet)] : L.unmeasured) ?? ''
    out.push(`### ${name} (${side})`, '', p.text, '')
    if (p.evidence_scope && p.evidence_scope !== 'full_text') out.push(`*${L.limited}*`, '')
    if (p.quote) out.push(`> ${p.quote}`, '')
  }
  return out
}

/** The two counts the page shows as its transparency feature: sides, then regions. */
function coverageLines(story: StoryDetail, L: Labels): string[] {
  const coverage = story.coverage
  if (!coverage) return []
  const sides = `- ${L.left}: ${coverage.left?.newsrooms ?? 0} · ${L.centre}: ${coverage.centre?.newsrooms ?? 0} · ${L.right}: ${coverage.right?.newsrooms ?? 0} · ${L.unmeasured}: ${coverage.unrated?.newsrooms ?? 0}`
  const regions = LANGUAGES
    .map(code => `${L[code]} ${coverage.by_language?.[code] ?? 0}/${coverage.newsrooms_tracked?.[code] ?? 0}`)
    .join(' · ')
  return [`## ${L.coverage}`, '', sides, `- ${L.regions}: ${regions}`, '']
}

/**
 * One article as a link out: who filed it and how it is marked, the headline in
 * the reader's language with the newsroom's own underneath, then its teaser.
 */
function articleLines(outlet: StorySource['outlet'], article: NonNullable<StorySource['article']>, L: Labels): string[] {
  const flags = [article.paywalled ? L.paywalled : null, article.is_opinion ? L.opinion : null].filter(Boolean).join(', ')
  const marks = flags ? `, ${flags}` : ''
  const title = article.title_translated && article.title_translated !== article.title
    ? `${article.title_translated} — *${article.title}*`
    : article.title
  const line = `- **${outlet.name}** (${L[outletZone(outlet)] ?? ''}, ${L[outlet.language] ?? outlet.language}${marks}) · ${date(article.published_at)}: [${title}](${article.url})`
  return article.teaser ? [line, `  ${article.teaser}`] : [line]
}

/** Every member article, newsroom by newsroom, in the order the page lists them. */
function sourceLines(story: StoryDetail, L: Labels): string[] {
  const out: string[] = []
  for (const source of story.sources ?? []) {
    for (const article of memberArticles(source)) out.push(...articleLines(source.outlet, article, L))
  }
  return out
}

/** Pieces about the subject rather than the event, under their own heading. */
function commentaryLines(story: StoryDetail, L: Labels): string[] {
  if (!story.commentary?.length) return []
  const out: string[] = ['', `## ${L.commentary}`, '']
  for (const link of story.commentary) {
    if (!link.article) continue
    out.push(`- **${link.outlet.name}** · ${date(link.article.published_at)}: [${link.article.title}](${link.article.url})`)
  }
  return out
}

export function storyMarkdown(story: StoryDetail, locale: Locale, site: string): string {
  const L = LABELS[locale]!
  const url = `${site}/${locale}/story/${story.slug}`
  const s = story.synthesis
  return [
    `# ${story.title}`,
    '',
    `> ${story.article_count} ${L.articles} · ${story.newsroom_count} ${L.newsrooms} · ${date(story.first_published_at)} · ${url}`,
    '',
    ...(s?.shared_facts ? [`## ${L.facts}`, '', s.shared_facts, ''] : []),
    ...(s?.insight ? [`## ${L.insight}`, '', s.insight, ''] : []),
    ...perspectiveLines(story, L),
    ...(s?.blind_spots ? [`## ${L.blind}`, '', s.blind_spots, ''] : []),
    ...coverageLines(story, L),
    `## ${L.sources}`,
    '',
    ...sourceLines(story, L),
    ...commentaryLines(story, L),
    '',
    '---',
    '',
    L.noVerdict ?? '',
    ''
  ].join('\n')
}

export function homeMarkdown(stories: StoryCard[], locale: Locale, site: string): string {
  const L = LABELS[locale]!
  const out: string[] = [
    `# ${L.site}`,
    '',
    `> ${site}/${locale} · [${L.methodology}](${site}/${locale}/methodik) · [${L.ai}](${site}/${locale}/ai) · [${L.outlets}](${site}/${locale}/outlet) · [${L.imprint}](${site}/${locale}/impressum)`,
    '',
    `## ${L.stories}`,
    ''
  ]
  for (const story of stories) {
    out.push(`- [${story.title}](${site}/${locale}/story/${story.slug}.md) — ${story.newsroom_count} ${L.newsrooms}, ${date(story.first_published_at)}`)
    if (story.summary) out.push(`  ${story.summary}`)
  }
  out.push('', '---', '', L.noVerdict ?? '', '')
  return out.join('\n')
}

export function llmsTxt(stories: StoryCard[], site: string): string {
  const out: string[] = [
    '# unbubble',
    '',
    '> Swiss news perspective platform. unbubble ingests articles from a hand-selected set of Swiss news outlets across the German-, French- and Italian-speaking regions, groups articles about the same event into stories, and publishes a trilingual, validated comparison of how the newsrooms frame it. It never republishes article text; every story links out to the originals. Political positions are the fög study\'s (University of Zurich), cited per title; unbubble renders no verdict.',
    '',
    'Every page is available as Markdown: append `.md` to a story URL, or request the page with `Accept: text/markdown`.',
    '',
    '## Site',
    ''
  ]
  for (const locale of LANGUAGES) {
    out.push(`- [Front page (${locale})](${site}/${locale}.md): today's stories with newsroom counts`)
  }
  out.push(
    `- [Methodology (de, full paper)](${site}/de/methodik): every threshold and model, read live from the running system`,
    `- [Archive (de)](${site}/de/archiv.md): every published story, filed under the Swiss calendar day it began, with a page per month and per day`,
    `- [Sources](${site}/de/outlet): every title read, with its measured position`,
    `- [AI use](${site}/de/ai): what a model wrote, what it cost, and every prompt verbatim`,
    `- [Imprint, privacy, crawler policy](${site}/de/impressum)`,
    `- [Source code (GitHub, FSL-1.1-ALv2)](${REPO_URL})`,
    `- [Sitemap](${site}/sitemap.xml)`,
    '',
    '## Recent stories (German; swap `/de/` for `/fr/` or `/it/`)',
    ''
  )
  for (const story of stories) {
    out.push(`- [${story.title}](${site}/de/story/${story.slug}.md): ${story.newsroom_count} newsrooms, ${date(story.first_published_at)}`)
  }
  out.push('')
  return out.join('\n')
}
