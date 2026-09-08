import type { BalanceReport, MethodologyReport, OutletDetail, OutletRead, PublisherDetail } from '~/client'
import { formatLean } from '~/utils/spectrum'
import de from '../../i18n/locales/de.json'
import fr from '../../i18n/locales/fr.json'
import it from '../../i18n/locales/it.json'

/**
 * Markdown for the pages that are not stories: the source list, an outlet or
 * publisher profile, the balance audit, the methodology, the imprint.
 *
 * Wherever a page's text lives in the locale files it is rendered from there,
 * with the same placeholders the page interpolates -- so the Markdown can
 * never say something the page does not. The methodology in particular is
 * walked generically: every entry of `paper` that has a `title` and a `p`
 * list is a section, in file order, so a restructured chapter list needs no
 * change here.
 */

type Locale = 'de' | 'fr' | 'it'
type Messages = Record<string, unknown>
const MESSAGES: Record<Locale, Messages> = { de, fr, it }

function msg(locale: Locale, path: string): string {
  let cursor: unknown = MESSAGES[locale]
  for (const key of path.split('.')) cursor = (cursor as Messages | undefined)?.[key]
  return typeof cursor === 'string' ? cursor : path
}

function node(locale: Locale, path: string): unknown {
  let cursor: unknown = MESSAGES[locale]
  for (const key of path.split('.')) cursor = (cursor as Messages | undefined)?.[key]
  return cursor
}

/** vue-i18n style `{name}` interpolation, and `1 x | {n} y` plurals when `n` is given. */
export function fill(text: string, params: Record<string, string | number> = {}, n?: number): string {
  let out = text
  if (n !== undefined && out.includes('|')) {
    const forms = out.split('|').map(s => s.trim())
    out = (n === 1 ? forms[0] : forms[forms.length - 1]) ?? out
  }
  return out.replace(/\{(\w+)\}/g, (_, key: string) => (key in params ? String(params[key]) : `{${key}}`))
}

const SIDE_KEY: Record<string, string> = { left: 'coverage.left', centre: 'coverage.centre', right: 'coverage.right' }

function sideOf(outlet: OutletRead): 'left' | 'centre' | 'right' | 'unmeasured' {
  const rating = outlet.ratings?.find(r => r.dimension === 'left_right')
  if (rating?.value != null) {
    if (rating.value <= (outlet.lean_left_max ?? -15)) return 'left'
    if (rating.value >= (outlet.lean_right_min ?? 15)) return 'right'
    return 'centre'
  }
  if (rating?.side === 'left' || rating?.side === 'right' || rating?.side === 'centre') return rating.side
  return 'unmeasured'
}

function sideLabel(locale: Locale, outlet: OutletRead): string {
  const side = sideOf(outlet)
  return side === 'unmeasured' ? msg(locale, 'spectrum.unmeasured') : msg(locale, SIDE_KEY[side]!)
}

/** One rating with its provenance: «−80 (fög, Politische Positionierung…, 2023, gemessener Titel: woz.ch)». */
function ratingLine(locale: Locale, outlet: OutletRead): string[] {
  const lines: string[] = []
  for (const rating of outlet.ratings ?? []) {
    const dim = msg(locale, `dimension.${rating.dimension}`)
    const value = rating.value != null
      ? (rating.dimension === 'left_right' ? formatLean(rating.value) : String(rating.value))
      : (rating.side ? `${msg(locale, SIDE_KEY[rating.side] ?? 'spectrum.unmeasured')} · ${msg(locale, 'spectrum.editorial')}` : '—')
    const c = rating.citation
    const cite = c ? ` — ${c.study}, ${c.year}${c.measured_title ? `, ${fill(msg(locale, 'outlet.measuredTitle'), { title: c.measured_title })}` : ''}${c.url ? ` (${c.url})` : ''}` : ''
    lines.push(`- ${dim}: **${value}** (${rating.scale})${cite}`)
  }
  return lines
}

function footer(locale: Locale): string[] {
  return ['', '---', '', msg(locale, 'story.noVerdict'), '']
}

export function outletsMarkdown(outlets: OutletRead[], locale: Locale, site: string): string {
  const newsrooms = new Set(outlets.map(o => o.newsroom.id)).size
  const owners = new Set(outlets.map(o => o.newsroom.owner.id)).size
  const out = [`# ${msg(locale, 'outlets.title')}`, '', `> ${fill(msg(locale, 'outlets.lede'), { outlets: outlets.length, newsrooms, owners })}`, '']
  out.push(`| ${msg(locale, 'outlets.col_title')} | ${msg(locale, 'outlets.col_language')} | ${msg(locale, 'outlet.newsroom')} | ${msg(locale, 'outlet.owner')} | ${msg(locale, 'outlets.col_position')} |`)
  out.push('|---|---|---|---|---|')
  const order: Record<string, number> = { left: 0, centre: 1, right: 2, unmeasured: 3 }
  const sorted = [...outlets].sort((a, b) => (order[sideOf(a)]! - order[sideOf(b)]!) || a.name.localeCompare(b.name))
  for (const o of sorted) {
    out.push(`| [${o.name}](${site}/${locale}/outlet/${o.slug}.md) | ${o.language.toUpperCase()} | ${o.newsroom.name} | [${o.newsroom.owner.name}](${site}/${locale}/publisher/${o.newsroom.owner.slug}.md) | ${sideLabel(locale, o)} |`)
  }
  out.push('', msg(locale, 'spectrum.legend'))
  return [...out, ...footer(locale)].join('\n')
}

export function outletMarkdown(outlet: OutletDetail, locale: Locale, site: string): string {
  const out = [`# ${outlet.name}`, '', `> ${outlet.url} · ${msg(locale, 'coverage.region_' + outlet.language)} · ${site}/${locale}/outlet/${outlet.slug}`, '']
  out.push(`- ${msg(locale, 'outlet.newsroom')}: ${outlet.newsroom.name}`)
  out.push(`- ${msg(locale, 'outlet.owner')}: [${outlet.newsroom.owner.name}](${site}/${locale}/publisher/${outlet.newsroom.owner.slug}.md)${outlet.newsroom.owner.legal_form ? ` (${outlet.newsroom.owner.legal_form})` : ''}`)
  if (outlet.paywall_model !== 'free') out.push(`- ${msg(locale, `outlet.paywall_${outlet.paywall_model}`)}`)
  out.push('', `## ${msg(locale, 'outlet.ratings')}`, '')
  const ratings = ratingLine(locale, outlet)
  out.push(...(ratings.length ? ratings : [`- ${msg(locale, 'outlet.noRating')} — ${msg(locale, 'outlet.noRatingHint')}`]))
  const description = (outlet.description_md as Record<string, string> | null | undefined)?.[locale]
  if (description) out.push('', description)
  return [...out, ...footer(locale)].join('\n')
}

export function publisherMarkdown(publisher: PublisherDetail, locale: Locale, site: string): string {
  const out = [`# ${publisher.name}`, '', `> ${site}/${locale}/publisher/${publisher.slug}`, '']
  if (publisher.legal_form) out.push(`- ${publisher.legal_form}`)
  if (publisher.ownership_type) out.push(`- ${msg(locale, `ownership.${publisher.ownership_type}`)}`)
  if (publisher.controlled_by) out.push(`- ${msg(locale, 'ownership.controlledBy')}: ${publisher.controlled_by}`)
  if (publisher.shareholders?.length) {
    out.push('', `## ${msg(locale, 'outlet.owner')}`, '')
    for (const s of publisher.shareholders as { name?: string, percent?: number, note?: string }[]) {
      out.push(`- ${s.name ?? '?'}${s.percent != null ? `: ${s.percent} %` : ` (${msg(locale, 'ownership.undisclosed')})`}${s.note ? ` — ${s.note}` : ''}`)
    }
  }
  if (publisher.key_people?.length) {
    out.push('', `## ${msg(locale, 'ownership.people')}`, '')
    for (const p of publisher.key_people as { name?: string, role?: string }[]) out.push(`- ${p.name ?? '?'}${p.role ? `, ${p.role}` : ''}`)
  }
  if (publisher.newsrooms?.length) {
    out.push('', `## ${msg(locale, 'outlet.newsroom')}`, '')
    for (const n of publisher.newsrooms as { name: string, outlets?: OutletRead[] }[]) {
      const titles = (n.outlets ?? []).map(o => `[${o.name}](${site}/${locale}/outlet/${o.slug}.md)`).join(', ')
      out.push(`- ${n.name}${titles ? `: ${titles}` : ''}`)
    }
  }
  if (publisher.ties?.length) {
    out.push('', `## ${msg(locale, 'ownership.entangledWith')}`, '')
    for (const t of publisher.ties as { name?: string, note?: string, via?: string }[]) out.push(`- ${t.name ?? '?'}${t.via ? ` (${msg(locale, 'ownership.via')} ${t.via})` : ''}${t.note ? ` — ${t.note}` : ''}`)
  }
  if (publisher.notes_md) out.push('', publisher.notes_md)
  if (publisher.source_url) out.push('', `${msg(locale, 'ownership.source')} ${publisher.source_url}`)
  return [...out, ...footer(locale)].join('\n')
}

export function balanceMarkdown(report: BalanceReport, locale: Locale, site: string): string {
  const page = report.page ?? ({} as NonNullable<BalanceReport['page']>)
  const lean = page.lean
  const regions = page.regions
  const analysis = page.analysis
  const out = [`# ${msg(locale, 'balance.title')}`, '', `> ${msg(locale, 'balance.lede')}`, '', msg(locale, 'balance.method'), '']
  out.push(`- ${msg(locale, 'balance.stat_stories')}: ${page.stories}`, `- ${msg(locale, 'balance.stat_articles')}: ${page.articles}`, `- ${msg(locale, 'balance.stat_newsrooms')}: ${page.newsrooms}`, `- ${msg(locale, 'balance.stat_outlets')}: ${page.outlets?.length ?? 0}`)
  out.push('', msg(locale, 'balance.countNote'))
  out.push('', `## 1. ${msg(locale, 'balance.agendaTitle')}`, '', msg(locale, 'balance.agendaIntro'), '')
  out.push(`### ${msg(locale, 'balance.presenceTitle')}`, '', `_${msg(locale, 'balance.unitLabel')}: ${msg(locale, 'balance.unitStories')}_`, '', msg(locale, 'balance.presenceHint'), '')
  out.push(`- ${msg(locale, 'coverage.left')}: ${lean?.with_left ?? 0}`, `- ${msg(locale, 'coverage.centre')}: ${lean?.with_centre ?? 0}`, `- ${msg(locale, 'coverage.right')}: ${lean?.with_right ?? 0}`)
  out.push('', `### ${msg(locale, 'balance.regionTitle')}`, '', `_${msg(locale, 'balance.unitLabel')}: ${msg(locale, 'balance.unitArticles')}_`, '', msg(locale, 'balance.regionHint'), '')
  for (const code of ['de', 'fr', 'it'] as const) {
    const articles = (regions?.articles as Record<string, number> | undefined)?.[code] ?? 0
    const tracked = (regions?.newsrooms_tracked as Record<string, number> | undefined)?.[code] ?? 0
    out.push(`- ${msg(locale, 'coverage.region_' + code)}: ${articles} (${msg(locale, 'balance.perNewsroom')}: ${tracked ? Math.round(articles / tracked) : 0})`)
  }
  if (page.outlets?.length) {
    out.push('', `### ${msg(locale, 'balance.outletTitle')}`, '', `_${msg(locale, 'balance.unitLabel')}: ${msg(locale, 'balance.unitArticles')}_`, '', msg(locale, 'balance.outletHint'), '')
    for (const o of page.outlets) out.push(`- ${o.name} (${o.language.toUpperCase()}, ${o.lean ? msg(locale, SIDE_KEY[o.lean] ?? 'spectrum.unmeasured') : msg(locale, 'spectrum.unmeasured')}): ${o.articles ?? 0}`)
  }
  out.push('', `## 2. ${msg(locale, 'balance.omissionsTitle')}`, '', msg(locale, 'balance.omissionsIntro'), '')
  out.push(`### ${msg(locale, 'balance.omissionBasisTitle')}`, '', `_${msg(locale, 'balance.unitLabel')}: ${msg(locale, 'balance.unitArticles')}_`, '', msg(locale, 'balance.omissionBasisHint'), '')
  out.push(`- ${msg(locale, 'balance.retrievedText')}: ${analysis?.retrieved_text_articles ?? 0}`, `- ${msg(locale, 'balance.limitedInput')}: ${analysis?.limited_input_articles ?? 0}`, `- ${msg(locale, 'balance.notAnalysed')}: ${analysis?.unanalysed_articles ?? 0}`, '', msg(locale, 'balance.noOmissionScore'))
  out.push('', `## 3. ${msg(locale, 'balance.languageTitle')}`, '', msg(locale, 'balance.languageIntro'), '')
  out.push(`### ${msg(locale, 'balance.framingTitle')}`, '', `_${msg(locale, 'balance.unitLabel')}: ${msg(locale, 'balance.unitArticles')}_`, '', msg(locale, 'balance.framingHint'), '')
  out.push(`- ${msg(locale, 'balance.framingEvidence')}: ${analysis?.framing_evidence_articles ?? 0}`, `- ${msg(locale, 'balance.basicFraming')}: ${analysis?.basic_framing_articles ?? 0}`, `- ${msg(locale, 'balance.notAnalysed')}: ${analysis?.unanalysed_articles ?? 0}`, '', msg(locale, 'balance.noFramingScore'))
  out.push('', `## 4. ${msg(locale, 'balance.absenceTitle')}`, '', msg(locale, 'balance.absenceIntro'), '')
  out.push(`### ${msg(locale, 'balance.asymmetryTitle')}`, '', `_${msg(locale, 'balance.unitLabel')}: ${msg(locale, 'balance.unitStories')}_`, '', msg(locale, 'balance.asymmetryHint'), '')
  out.push(`- ${msg(locale, 'balance.noLeft')}: ${lean?.right_not_left ?? 0}`, `- ${msg(locale, 'balance.noRight')}: ${lean?.left_not_right ?? 0}`, `- ${msg(locale, 'balance.bothSides')}: ${lean?.both_sides ?? 0}`, `- ${msg(locale, 'balance.neitherSide')}: ${lean?.neither_side ?? 0}`)
  out.push('', `### ${msg(locale, 'balance.onlyRegionTitle')}`, '', `_${msg(locale, 'balance.unitLabel')}: ${msg(locale, 'balance.unitStories')}_`, '', msg(locale, 'balance.onlyRegionHint'), '')
  for (const code of ['de', 'fr', 'it'] as const) {
    const only = (regions?.only as Record<string, number> | undefined)?.[code] ?? 0
    out.push(`- ${msg(locale, 'coverage.region_' + code)}: ${only}`)
  }
  out.push('', `### ${msg(locale, 'balance.perspectiveTitle')}`, '', `_${msg(locale, 'balance.unitLabel')}: ${msg(locale, 'balance.unitStories')}_`, '', msg(locale, 'balance.perspectiveHint'), '')
  out.push(`- ${msg(locale, 'balance.uniqueStories')}: ${page.unique_perspective_stories ?? 0}`, `- ${msg(locale, 'balance.multipleStories')}: ${page.multiple_perspective_stories ?? 0}`)
  out.push('', `## ${msg(locale, 'balance.provenanceTitle')}`, '', msg(locale, 'balance.provenanceHint'), '')
  out.push(`- ${msg(locale, 'balance.measuredArticles')}: ${page.measured_articles ?? 0}`, `- ${msg(locale, 'balance.editorialArticles')}: ${page.editorial_articles ?? 0}`)
  out.push('', `[${msg(locale, 'nav.balance')}](${site}/${locale}/balance)`)
  return [...out, ...footer(locale)].join('\n')
}

interface PaperSection { title: string, p: string[], steps?: { title: string, detail: string, note?: string }[], reviewHuman?: string, reviewTriage?: string, sport?: string }

export function methodologyMarkdown(report: MethodologyReport | null, outlets: OutletRead[], locale: Locale, site: string): string {
  const params = methodologyFigures(report, outlets, msg(locale, 'methodology.noneOnSide'))
  const triage = triageInForce(report)
  const out: string[] = []

  if (locale === 'de') {
    // The long German text, walked in file order: every `paper` entry with a
    // title and paragraphs is a chapter. Numbered figures and dated samples
    // stay on the page; the prose is what an agent needs.
    const paper = node('de', 'paper') as Record<string, unknown>
    out.push(`# ${msg('de', 'paper.title')}`, '', `> ${fill(msg('de', 'paper.subtitle'), params)} · ${site}/de/methodik`, '')
    const sport = report?.parameters.story_gate?.sport_filtered === true
    for (const [key, raw] of Object.entries(paper)) {
      const section = raw as Partial<PaperSection>
      if (!section || typeof section !== 'object' || typeof section.title !== 'string' || !Array.isArray(section.p)) continue
      out.push(`## ${section.title}`, '')
      for (const paragraph of section.p) {
        if (paragraph === '{review}') {
          const sentence = triage ? section.reviewTriage : section.reviewHuman
          if (sentence) out.push(fill(sentence, params), '')
          continue
        }
        out.push(fill(paragraph, params), '')
      }
      if (key === 'story' && sport && section.sport) out.push(fill(section.sport, params), '')
      for (const step of section.steps ?? []) {
        out.push(`- **${step.title}** — ${fill(step.detail, params)}${step.note ? ` _(${fill(step.note, params)})_` : ''}`)
      }
      if (section.steps?.length) out.push('')
    }
    // The compact parameter block, as label: value.
    const technik = node('de', 'paper.technik') as { title?: string, intro?: string, rows?: Record<string, string> } | undefined
    if (technik?.rows) {
      out.push(`## ${technik.title ?? 'Technik'}`, '')
      if (technik.intro) out.push(fill(technik.intro, params), '')
      const oneModel = params.modelExtraction === params.modelSynthesis
      for (const [key, label] of Object.entries(technik.rows)) {
        if (key.endsWith('Value') || key.endsWith('ValueSame')) continue
        const valueKey = key === 'llm' && oneModel && technik.rows[`${key}ValueSame`] ? `${key}ValueSame` : `${key}Value`
        const value = technik.rows[valueKey]
        if (value) out.push(`- ${label}: ${fill(value, params)}`)
      }
      out.push('')
    }
    const refs = node('de', 'paper.references') as { title?: string, items?: { label: string, url: string }[] } | undefined
    if (refs?.items?.length) {
      out.push(`## ${refs.title ?? 'Literatur'}`, '')
      for (const ref of refs.items) out.push(`- [${ref.label}](${ref.url})`)
      out.push('')
    }
  } else {
    out.push(`# ${msg(locale, 'methodology.title')}`, '', `> ${msg(locale, 'methodology.intro')} · ${site}/${locale}/methodik`, '')
    const sections = node(locale, 'methodology.sections') as { h: string, p: string[] }[]
    for (const section of sections ?? []) {
      out.push(`## ${section.h}`, '')
      for (const paragraph of section.p) {
        if (paragraph === '{review}') {
          out.push(fill(msg(locale, triage ? 'methodology.reviewTriage' : 'methodology.reviewHuman'), params), '')
          continue
        }
        out.push(fill(paragraph, params), '')
      }
    }
  }
  return [...out, ...footer(locale)].join('\n')
}

export interface ImprintOperator { name: string, address: string[], person: string, uid: string, register: string, email: string }

export function imprintMarkdown(operator: ImprintOperator, report: MethodologyReport | null, locale: Locale, site: string): string {
  const params = {
    email: operator.email,
    cookie: 'unbubble_lang',
    userAgent: report?.parameters.ingestion.user_agent ?? 'UnbubbleBot (+https://unbubble.ch/bot)',
    retentionDays: report?.parameters.ingestion.article_retention_days ?? 30
  }
  const out = [`# ${msg(locale, 'imprint.title')}`, '', `> ${msg(locale, 'imprint.intro')} · ${site}/${locale}/impressum`, '']
  out.push(`## ${msg(locale, 'imprint.operator.h')}`, '')
  if (operator.name || operator.address.length) out.push(`- ${msg(locale, 'imprint.operator.responsible')}: ${[operator.name, ...operator.address].filter(Boolean).join(', ')}`)
  if (operator.person) out.push(`- ${msg(locale, 'imprint.operator.person')}: ${operator.person}`)
  if (operator.uid) out.push(`- ${msg(locale, 'imprint.operator.uid')} ${operator.uid}`)
  if (operator.register) out.push(`- ${msg(locale, 'imprint.operator.registerNo')} ${operator.register}`)
  out.push(`- ${msg(locale, 'imprint.operator.contact')}: ${operator.email}`, `- ${msg(locale, 'imprint.operator.hosting')}: ${msg(locale, 'imprint.operator.hostingValue')}`, '')
  const sections = node(locale, 'imprint.sections') as { h: string, p: string[] }[]
  for (const section of sections ?? []) {
    out.push(`## ${section.h}`, '')
    for (const paragraph of section.p) out.push(fill(paragraph, params), '')
  }
  return out.join('\n')
}
