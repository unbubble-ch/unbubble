import type { AiReport, ArchiveDay, ArchiveDayPage, BalanceReport, MethodologyReport, StatisticsReport, OutletDetail, OutletRead, PublisherDetail, RatingRead } from '~/client'
import {
  ARCHIVE_PATH, archiveFormat, archiveMonths, archiveYears, dayPath, findMonth, firstDay, monthPath,
  neighbourMonths, parseIsoDay, standalone, type ArchiveMonth, type CalendarMonth
} from '#shared/domain/archive'
import { ROW_PROMPTS } from '#shared/domain/aiPrompts'
import { formatLean, outletZone } from '#shared/domain/spectrum'
import { filmSources } from '#shared/domain/film'
import { LANGUAGES, type Locale } from '#shared/domain/locales'
import { REPO_URL } from '#shared/site'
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
function fill(text: string, params: Record<string, string | number> = {}, n?: number): string {
  let out = text
  if (n !== undefined && out.includes('|')) {
    const forms = out.split('|').map(s => s.trim())
    out = (n === 1 ? forms[0] : forms.at(-1)) ?? out
  }
  return out.replace(/\{(\w+)\}/g, (_, key: string) => (key in params ? String(params[key]) : `{${key}}`))
}

const SIDE_KEY: Record<string, string> = { left: 'coverage.left', centre: 'coverage.centre', right: 'coverage.right' }

function sideLabel(locale: Locale, outlet: OutletRead): string {
  const side = outletZone(outlet)
  return side === 'unmeasured' ? msg(locale, 'spectrum.unmeasured') : msg(locale, SIDE_KEY[side]!)
}

/** The measured number, or the side unbubble classified when no study put a value on it. */
function ratingValue(locale: Locale, rating: RatingRead): string {
  if (rating.value != null) {
    return rating.dimension === 'left_right' ? formatLean(rating.value) : String(rating.value)
  }
  if (!rating.side) return '—'
  const side = msg(locale, SIDE_KEY[rating.side] ?? 'spectrum.unmeasured')
  return `${side} · ${msg(locale, 'spectrum.editorial')}`
}

/** «— fög, 2026, gemessener Titel: WochenZeitung (url)»: a rating never travels without it. */
function ratingCitation(locale: Locale, citation: RatingRead['citation'] | null): string {
  if (!citation) return ''
  const title = citation.measured_title
    ? `, ${fill(msg(locale, 'outlet.measuredTitle'), { title: citation.measured_title })}`
    : ''
  const url = citation.url ? ` (${citation.url})` : ''
  return ` — ${citation.study}, ${citation.year}${title}${url}`
}

/** One rating with its provenance: «−80 (fög, Politische Positionierung…, 2026, gemessener Titel: WochenZeitung)». */
function ratingLine(locale: Locale, outlet: OutletRead): string[] {
  return (outlet.ratings ?? []).map((rating) => {
    const dim = msg(locale, `dimension.${rating.dimension}`)
    return `- ${dim}: **${ratingValue(locale, rating)}** (${rating.scale})${ratingCitation(locale, rating.citation)}`
  })
}

function footer(locale: Locale): string[] {
  return ['', '---', '', msg(locale, 'story.noVerdict'), '']
}

export function outletsMarkdown(outlets: OutletRead[], locale: Locale, site: string): string {
  const newsrooms = new Set(outlets.map(o => o.newsroom.id)).size
  const owners = new Set(outlets.map(o => o.newsroom.owner.id)).size
  const out = [
    `# ${msg(locale, 'outlets.title')}`,
    '',
    `> ${fill(msg(locale, 'outlets.lede'), { outlets: outlets.length, newsrooms, owners })}`,
    '',
    `| ${msg(locale, 'outlets.col_title')} | ${msg(locale, 'outlets.col_language')} | ${msg(locale, 'outlet.newsroom')} | ${msg(locale, 'outlet.owner')} | ${msg(locale, 'outlets.col_position')} |`,
    '|---|---|---|---|---|'
  ]
  const order: Record<string, number> = { left: 0, centre: 1, right: 2, unmeasured: 3 }
  const sorted = [...outlets].sort((a, b) => (order[outletZone(a)]! - order[outletZone(b)]!) || a.name.localeCompare(b.name))
  for (const o of sorted) {
    out.push(`| [${o.name}](${site}/${locale}/outlet/${o.slug}.md) | ${o.language.toUpperCase()} | ${o.newsroom.name} | [${o.newsroom.owner.name}](${site}/${locale}/publisher/${o.newsroom.owner.slug}.md) | ${sideLabel(locale, o)} |`)
  }
  // `spectrum.legend` explains the dots, and this table has none: the column
  // states a side, so what it needs said is where that side comes from.
  out.push('', msg(locale, 'spectrum.sourceNote'))
  return [...out, ...footer(locale)].join('\n')
}

export function outletMarkdown(outlet: OutletDetail, locale: Locale, site: string): string {
  const owner = outlet.newsroom.owner
  const legalForm = owner.legal_form ? ` (${owner.legal_form})` : ''
  const out = [
    `# ${outlet.name}`,
    '',
    `> ${outlet.url} · ${msg(locale, 'coverage.region_' + outlet.language)} · ${site}/${locale}/outlet/${outlet.slug}`,
    '',
    `- ${msg(locale, 'outlet.newsroom')}: ${outlet.newsroom.name}`,
    `- ${msg(locale, 'outlet.owner')}: [${owner.name}](${site}/${locale}/publisher/${owner.slug}.md)${legalForm}`
  ]
  if (outlet.paywall_model !== 'free') {
    const paywall = msg(locale, `outlet.paywall_${outlet.paywall_model}`)
    out.push(`- ${paywall}`)
  }
  out.push('', `## ${msg(locale, 'outlet.ratings')}`, '')
  const ratings = ratingLine(locale, outlet)
  out.push(...(ratings.length ? ratings : [`- ${msg(locale, 'outlet.noRating')} — ${msg(locale, 'outlet.noRatingHint')}`]))
  const description = (outlet.description_md as Record<string, string> | null | undefined)?.[locale]
  if (description) out.push('', description)
  return [...out, ...footer(locale)].join('\n')
}

interface Shareholder { name?: string, percent?: number, note?: string }
interface KeyPerson { name?: string, role?: string }
interface PublisherNewsroom { name: string, outlets?: OutletRead[] }
interface Tie { name?: string, note?: string, via?: string }

/** A holder with no published percentage still appears: «not disclosed» is the commonest honest answer. */
function shareholderLine(locale: Locale, holder: Shareholder): string {
  const share = holder.percent != null ? `: ${holder.percent} %` : ` (${msg(locale, 'ownership.undisclosed')})`
  const note = holder.note ? ` — ${holder.note}` : ''
  return `- ${holder.name ?? '?'}${share}${note}`
}

/** A named person from the public record, with the role they hold. */
function personLine(person: KeyPerson): string {
  const role = person.role ? `, ${person.role}` : ''
  return `- ${person.name ?? '?'}${role}`
}

/** A newsroom with the mastheads that answer to it, each linked to its own page. */
function newsroomLine(locale: Locale, site: string, newsroom: PublisherNewsroom): string {
  const titles = (newsroom.outlets ?? []).map(o => `[${o.name}](${site}/${locale}/outlet/${o.slug}.md)`).join(', ')
  const mastheads = titles ? `: ${titles}` : ''
  return `- ${newsroom.name}${mastheads}`
}

/** A co-holding, with the vehicle it runs through where one is known. */
function tieLine(locale: Locale, tie: Tie): string {
  const via = tie.via ? ` (${msg(locale, 'ownership.via')} ${tie.via})` : ''
  const note = tie.note ? ` — ${tie.note}` : ''
  return `- ${tie.name ?? '?'}${via}${note}`
}

export function publisherMarkdown(publisher: PublisherDetail, locale: Locale, site: string): string {
  const out = [`# ${publisher.name}`, '', `> ${site}/${locale}/publisher/${publisher.slug}`, '']
  if (publisher.legal_form) out.push(`- ${publisher.legal_form}`)
  if (publisher.ownership_type) {
    const type = msg(locale, `ownership.${publisher.ownership_type}`)
    out.push(`- ${type}`)
  }
  if (publisher.controlled_by) out.push(`- ${msg(locale, 'ownership.controlledBy')}: ${publisher.controlled_by}`)
  if (publisher.shareholders?.length) {
    const holders = publisher.shareholders as Shareholder[]
    out.push('', `## ${msg(locale, 'outlet.owner')}`, '', ...holders.map(holder => shareholderLine(locale, holder)))
  }
  if (publisher.key_people?.length) {
    const people = publisher.key_people as KeyPerson[]
    out.push('', `## ${msg(locale, 'ownership.people')}`, '', ...people.map(personLine))
  }
  if (publisher.newsrooms?.length) {
    const newsrooms = publisher.newsrooms as PublisherNewsroom[]
    out.push('', `## ${msg(locale, 'outlet.newsroom')}`, '', ...newsrooms.map(n => newsroomLine(locale, site, n)))
  }
  if (publisher.ties?.length) {
    const ties = publisher.ties as Tie[]
    out.push('', `## ${msg(locale, 'ownership.entangledWith')}`, '', ...ties.map(tie => tieLine(locale, tie)))
  }
  if (publisher.notes_md) out.push('', publisher.notes_md)
  if (publisher.source_url) out.push('', `${msg(locale, 'ownership.source')} ${publisher.source_url}`)
  return [...out, ...footer(locale)].join('\n')
}

/** A figure block: the heading, the unit the numbers are counted in, the line
 * that explains them, then the numbers themselves. Every block on the balance
 * page states its unit, because stories and articles answer different questions
 * and a reader comparing two blocks has to know which one is in front of them. */
function figures(locale: Locale, heading: string, unit: string, hint: string, rows: string[]): string[] {
  const unitLine = `_${msg(locale, 'balance.unitLabel')}: ${msg(locale, unit)}_`
  return [`### ${msg(locale, heading)}`, '', unitLine, '', msg(locale, hint), '', ...rows]
}

/** A numbered chapter of the balance page, with its introduction. */
function chapter(locale: Locale, n: number, heading: string, intro: string): string[] {
  return ['', `## ${n}. ${msg(locale, heading)}`, '', msg(locale, intro), '']
}

export function balanceMarkdown(report: BalanceReport, locale: Locale, site: string): string {
  const page = report.page ?? ({} as NonNullable<BalanceReport['page']>)
  const lean = page.lean
  const regions = page.regions
  const analysis = page.analysis
  const bullet = (key: string, value: string | number | undefined) => `- ${msg(locale, key)}: ${value}`
  const block = (heading: string, unit: string, hint: string, rows: string[]) => figures(locale, heading, unit, hint, rows)

  const regionRows = LANGUAGES.map((code) => {
    const articles = (regions?.articles as Record<string, number> | undefined)?.[code] ?? 0
    const tracked = (regions?.newsrooms_tracked as Record<string, number> | undefined)?.[code] ?? 0
    const perNewsroom = tracked ? Math.round(articles / tracked) : 0
    return `- ${msg(locale, 'coverage.region_' + code)}: ${articles} (${msg(locale, 'balance.perNewsroom')}: ${perNewsroom})`
  })
  const outletRows = (page.outlets ?? []).map((outlet) => {
    const side = outlet.lean ? msg(locale, SIDE_KEY[outlet.lean] ?? 'spectrum.unmeasured') : msg(locale, 'spectrum.unmeasured')
    return `- ${outlet.name} (${outlet.language.toUpperCase()}, ${side}): ${outlet.articles ?? 0}`
  })
  const onlyRows = LANGUAGES.map((code) => {
    const only = (regions?.only as Record<string, number> | undefined)?.[code] ?? 0
    return `- ${msg(locale, 'coverage.region_' + code)}: ${only}`
  })

  const out = [
    `# ${msg(locale, 'balance.title')}`, '', `> ${msg(locale, 'balance.lede')}`, '', msg(locale, 'balance.method'), '',
    bullet('balance.stat_stories', page.stories),
    bullet('balance.stat_articles', page.articles),
    bullet('balance.stat_newsrooms', page.newsrooms),
    bullet('balance.stat_outlets', page.outlets?.length ?? 0),
    '', msg(locale, 'balance.countNote'),
    ...chapter(locale, 1, 'balance.agendaTitle', 'balance.agendaIntro'),
    ...block('balance.presenceTitle', 'balance.unitStories', 'balance.presenceHint', [
      bullet('coverage.left', lean?.with_left ?? 0),
      bullet('coverage.centre', lean?.with_centre ?? 0),
      bullet('coverage.right', lean?.with_right ?? 0)
    ]),
    '',
    ...block('balance.regionTitle', 'balance.unitArticles', 'balance.regionHint', regionRows),
    ...(outletRows.length ? ['', ...block('balance.outletTitle', 'balance.unitArticles', 'balance.outletHint', outletRows)] : []),
    ...chapter(locale, 2, 'balance.omissionsTitle', 'balance.omissionsIntro'),
    ...block('balance.omissionBasisTitle', 'balance.unitArticles', 'balance.omissionBasisHint', [
      bullet('balance.retrievedText', analysis?.retrieved_text_articles ?? 0),
      bullet('balance.limitedInput', analysis?.limited_input_articles ?? 0),
      bullet('balance.notAnalysed', analysis?.unanalysed_articles ?? 0),
      '', msg(locale, 'balance.noOmissionScore')
    ]),
    ...chapter(locale, 3, 'balance.languageTitle', 'balance.languageIntro'),
    ...block('balance.framingTitle', 'balance.unitArticles', 'balance.framingHint', [
      bullet('balance.framingEvidence', analysis?.framing_evidence_articles ?? 0),
      bullet('balance.basicFraming', analysis?.basic_framing_articles ?? 0),
      bullet('balance.notAnalysed', analysis?.unanalysed_articles ?? 0),
      '', msg(locale, 'balance.noFramingScore')
    ]),
    ...chapter(locale, 4, 'balance.absenceTitle', 'balance.absenceIntro'),
    ...block('balance.asymmetryTitle', 'balance.unitStories', 'balance.asymmetryHint', [
      bullet('balance.noLeft', lean?.right_not_left ?? 0),
      bullet('balance.noRight', lean?.left_not_right ?? 0),
      bullet('balance.bothSides', lean?.both_sides ?? 0),
      bullet('balance.neitherSide', lean?.neither_side ?? 0)
    ]),
    '',
    ...block('balance.onlyRegionTitle', 'balance.unitStories', 'balance.onlyRegionHint', onlyRows),
    '',
    ...block('balance.perspectiveTitle', 'balance.unitStories', 'balance.perspectiveHint', [
      bullet('balance.uniqueStories', page.unique_perspective_stories ?? 0),
      bullet('balance.multipleStories', page.multiple_perspective_stories ?? 0)
    ]),
    '', `## ${msg(locale, 'balance.provenanceTitle')}`, '', msg(locale, 'balance.provenanceHint'), '',
    bullet('balance.measuredArticles', page.measured_articles ?? 0),
    bullet('balance.editorialArticles', page.editorial_articles ?? 0),
    '', `[${msg(locale, 'nav.balance')}](${site}/${locale}/balance)`
  ]
  return [...out, ...footer(locale)].join('\n')
}

interface PaperSection { title: string, p: string[], steps?: { title: string, detail: string, note?: string }[], reviewHuman?: string, reviewTriage?: string, sport?: string }

type Params = Record<string, string | number>

/**
 * One chapter: its paragraphs, the review sentence the publication mode in
 * force makes true, and any list of steps. `{review}` stands in the prose for
 * whichever of the two sentences applies, so the locale file carries both and
 * the running system decides.
 */
function paperSection(section: Partial<PaperSection>, params: Params, mode: { triage: boolean, sport: boolean }): string[] {
  const out: string[] = [`## ${section.title}`, '']
  for (const paragraph of section.p ?? []) {
    if (paragraph !== '{review}') {
      out.push(fill(paragraph, params), '')
      continue
    }
    const sentence = mode.triage ? section.reviewTriage : section.reviewHuman
    if (sentence) out.push(fill(sentence, params), '')
  }
  if (mode.sport && section.sport) out.push(fill(section.sport, params), '')
  out.push(...stepLines(section.steps ?? [], params))
  return out
}

/** A chapter's numbered steps, each with the aside the locale file gives it. */
function stepLines(steps: NonNullable<PaperSection['steps']>, params: Params): string[] {
  if (!steps.length) return []
  const lines = steps.map((step) => {
    const note = step.note ? ` _(${fill(step.note, params)})_` : ''
    return `- **${step.title}** — ${fill(step.detail, params)}${note}`
  })
  return [...lines, '']
}

/** The compact parameter block, as label: value. */
function technikLines(locale: Locale, params: Params): string[] {
  const technik = node(locale, 'paper.technik') as { title?: string, intro?: string, rows?: Record<string, string> } | undefined
  const rows = technik?.rows
  if (!rows) return []
  const out = [`## ${technik?.title ?? 'Technik'}`, '']
  if (technik?.intro) out.push(fill(technik.intro, params), '')
  // Naming the same model twice in one line reads like a mistake, so that row
  // collapses to a single mention when extraction, synthesis and review share it.
  const allSameModel = params.modelExtraction === params.modelSynthesis && params.modelSynthesis === params.modelReview
  for (const [key, label] of Object.entries(rows)) {
    if (key.endsWith('Value') || key.endsWith('ValueSame')) continue
    const valueKey = key === 'llm' && allSameModel && rows[`${key}ValueSame`] ? `${key}ValueSame` : `${key}Value`
    const value = rows[valueKey]
    if (value) out.push(`- ${label}: ${fill(value, params)}`)
  }
  out.push('')
  return out
}

function referenceLines(locale: Locale): string[] {
  const refs = node(locale, 'paper.references') as { title?: string, items?: { label: string, url: string }[] } | undefined
  if (!refs?.items?.length) return []
  return [`## ${refs.title ?? 'Literatur'}`, '', ...refs.items.map(ref => `- [${ref.label}](${ref.url})`), '']
}

export function methodologyMarkdown(report: MethodologyReport | null, outlets: OutletRead[], locale: Locale, site: string): string {
  const params = methodologyFigures(report, outlets, msg(locale, 'methodology.noneOnSide'))
  const triage = triageInForce(report)
  const sport = report?.parameters.story_gate?.sport_filtered === true

  // The long text, walked in file order: every `paper` entry with a title and
  // paragraphs is a chapter, in all three locales. Numbered figures and dated
  // samples stay on the page; the prose is what an agent needs.
  const paper = node(locale, 'paper') as Record<string, unknown>
  const out: string[] = [`# ${msg(locale, 'paper.title')}`, '', `> ${fill(msg(locale, 'paper.subtitle'), params)} · ${site}/${locale}/methodik`, '']
  for (const [key, raw] of Object.entries(paper)) {
    const section = raw as Partial<PaperSection>
    if (!section || typeof section !== 'object' || typeof section.title !== 'string' || !Array.isArray(section.p)) continue
    out.push(...paperSection(section, params, { triage, sport: sport && key === 'story' }))
  }
  out.push(...technikLines(locale, params), ...referenceLines(locale))
  return [...out, ...footer(locale)].join('\n')
}

/**
 * `/ai` as Markdown: the argument, the inventory, the numbers, and every
 * prompt in full.
 *
 * The prompts are the reason this twin matters more than the others. An agent
 * reading the site can take the exact instructions we send a model, including
 * the digest that ties a published paragraph to the wording behind it, without
 * expanding seventeen `<details>` elements in a browser.
 */
export function aiMarkdown(report: AiReport | null, locale: Locale, site: string): string {
  const usage = report?.usage
  const dash = '…'
  const millions = (value: number | undefined) =>
    value === undefined ? dash : (value / 1_000_000).toFixed(1)
  const num = (value: number | undefined, digits = 0) =>
    value === undefined ? dash : value.toFixed(digits)
  const storyCount = Math.max(1, report?.corpus?.stories_in_window ?? 1)
  const fp = report?.footprint
  const per = (value: number | undefined, factor: number) =>
    value === undefined ? undefined : (value * factor) / storyCount
  const params: Params = {
    windowDays: usage?.window_days ?? dash,
    calls: usage?.calls ?? dash,
    promptTokens: millions(usage?.prompt_tokens),
    cachedTokens: millions(usage?.cached_prompt_tokens),
    completionTokens: millions(usage?.completion_tokens),
    cacheShare: usage?.prompt_tokens
      ? Math.round((usage.cached_prompt_tokens / usage.prompt_tokens) * 100)
      : dash,
    paidUsd: report ? report.cost.paid_usd.toFixed(2) : dash,
    alternativeModel: report?.cost.alternative_model ?? dash,
    alternativeChf: report ? report.cost.alternative_chf.toFixed(2) : dash,
    inRate: report ? report.cost.alternative_input_rate_chf.toFixed(2) : dash,
    outRate: report ? report.cost.alternative_output_rate_chf.toFixed(2) : dash,
    retentionDays: report?.fulltext_retention_days ?? dash,
    quoteMaxWords: report?.quote_max_words ?? dash,
    billedTokens: millions(fp?.billed_prompt_tokens),
    kwh: num(fp?.kwh, 1),
    litres: num(fp?.litres),
    co2: num(fp?.grams_co2 === undefined ? undefined : fp.grams_co2 / 1000, 1),
    streamingHours: num(fp?.streaming_hours),
    beefGrams: num(fp?.beef_grams, 1),
    outlets: report?.corpus?.outlets ?? dash,
    newsrooms: report?.corpus?.newsrooms ?? dash,
    articles7d: report?.corpus?.articles_last_7d ?? dash,
    synthesisModel: (() => {
      const use = report?.models?.find(m => m.job === 'synthesis')
      return use?.served_as ?? use?.model ?? dash
    })(),
    storiesInWindow: report?.corpus?.stories_in_window ?? dash,
    costPerStory: report ? (report.cost.paid_usd / storyCount).toFixed(2) : dash,
    costPerDay: report?.usage.window_days ? (report.cost.paid_usd / report.usage.window_days).toFixed(2) : dash,
    whPerStory: num(per(fp?.kwh, 1000)),
    mlPerStory: num(per(fp?.litres, 1000)),
    streamingMinutesPerStory: num(per(fp?.streaming_hours, 60)),
    promptCount: report?.prompts?.length ?? dash
  }
  const section = (key: string) => {
    const node_ = node(locale, `ai.${key}`) as { title?: string, p?: string[] } | undefined
    if (!node_?.title) return []
    const out = [`## ${node_.title}`, '']
    for (const paragraph of node_.p ?? []) out.push(fill(paragraph, params), '')
    return out
  }

  const out: string[] = [
    `# ${msg(locale, 'ai.title')}`,
    '',
    `> ${msg(locale, 'ai.subtitle')} · ${site}/${locale}/ai`,
    '',
    ...section('abwaegung'),
    ...section('wo')
  ]

  // Grouped exactly as the page groups it, and with each prompt's full text
  // inline: the Markdown twin has no dialog to open, and its readers are the
  // ones most likely to want the wording.
  const rows = (node(locale, 'ai.wo.rows') as { what: string, who: string, group: string }[]) ?? []
  const byName = new Map((report?.prompts ?? []).map(p => [p.name, p]))
  // `extract.md` backs three rows and `synthesis_alpha.md` two, so the text goes in
  // once, under the first step that uses it; later rows name it instead.
  const printed = new Set<string>()
  let group = ''
  rows.forEach((row, index) => {
    if (row.group !== group) {
      group = row.group
      out.push('', `### ${msg(locale, `ai.wo.group.${group}.title`)}`, '',
        `_${msg(locale, `ai.wo.group.${group}.note`)}_`, '')
    }
    out.push(`- **${fill(row.what, params)}** ${fill(row.who, params)}`)
    for (const name of ROW_PROMPTS[index] ?? []) {
      const prompt = byName.get(name)
      if (!prompt) continue
      const title = msg(locale, `ai.prompts.item.${name}.title`)
      if (printed.has(name)) {
        out.push(`  ${title}: \`${prompt.name}.md\``)
        continue
      }
      printed.add(name)
      out.push('', `#### ${title}`, '',
        `\`${prompt.name}.md\` · \`${prompt.digest}\``, '', '```', prompt.text.trimEnd(), '```', '')
    }
  })
  out.push('')
  for (const paragraph of (node(locale, 'ai.wo.instructions') as string[]) ?? []) {
    out.push(fill(paragraph, params), '')
  }
  out.push(msg(locale, 'ai.wo.marks'), '', msg(locale, 'ai.wo.bounds'), '')

  out.push(...section('nicht'), ...section('modelle'))
  for (const use of report?.models ?? []) {
    const served = use.served_as ? `${use.served_as} (\`${use.model}\`)` : `\`${use.model}\``
    out.push(`- ${msg(locale, `ai.modelle.job.${use.job}`)}: ${served}`)
  }
  if ((report?.models ?? []).some(m => m.served_as)) out.push('', msg(locale, 'ai.modelle.aliasNote'))
  out.push('', `## ${msg(locale, 'ai.kosten.title')}`, '', `_${fill(msg(locale, 'ai.kosten.window'), params)}_`, '')
  for (const paragraph of (node(locale, 'ai.kosten.p') as string[]) ?? []) out.push(fill(paragraph, params), '')
  out.push(...section('verbrauch'), `_${fill(msg(locale, 'ai.verbrauch.window'), params)}_`, '')
  for (const key of ['kwh', 'streamingHours', 'litres', 'beefGrams', 'co2'] as const) {
    out.push(`- ${msg(locale, `ai.verbrauch.row.${key}`)}: ${params[key]} ${msg(locale, `ai.verbrauch.unit.${key}`)}`)
  }
  out.push('', fill(msg(locale, 'ai.verbrauch.perStory'), params), '', msg(locale, 'ai.verbrauch.comparisonCaveat'), '')
  out.push(`**${msg(locale, 'ai.verbrauch.sourcesTitle')}**`, '')
  for (const source of (node(locale, 'ai.verbrauch.sources') as string[]) ?? []) out.push(`- ${source}`)
  out.push('')

  out.push(...section('fehler'))
  out.push(
    msg(locale, report?.human_approves_every_text ? 'ai.fehler.reviewHuman' : 'ai.fehler.reviewTriage'),
    ''
  )
  out.push(...section('widerspruch'))
  return [...out, ...footer(locale)].join('\n')
}

/** The about page: what unbubble is, and a link to the film in the reader's language. */
export function aboutMarkdown(locale: Locale, site: string): string {
  const out = [`# ${msg(locale, 'about.title')}`, '', `> ${msg(locale, 'about.intro')} · ${site}/${locale}/about`, '']
  out.push(`- ${msg(locale, 'about.filmLabel')}: ${site}${filmSources(locale).video}`, '')
  const sections = node(locale, 'about.sections') as { h: string, p: string[] }[]
  for (const section of sections ?? []) {
    out.push(`## ${section.h}`, '')
    for (const paragraph of section.p) out.push(paragraph, '')
  }
  out.push(fill(msg(locale, 'about.more'), {
    methodology: `[${msg(locale, 'nav.methodology')}](${site}/${locale}/methodik)`,
    ai: `[${msg(locale, 'nav.ai')}](${site}/${locale}/ai)`,
    github: `[GitHub](${REPO_URL})`
  }))
  return out.join('\n')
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
  out.push(
    `- ${msg(locale, 'imprint.operator.contact')}: ${operator.email}`,
    `- ${msg(locale, 'imprint.operator.hosting')}: ${msg(locale, 'imprint.operator.hostingValue')}`,
    `- ${msg(locale, 'imprint.operator.source')}: ${REPO_URL} (FSL-1.1-ALv2)`,
    ''
  )
  const sections = node(locale, 'imprint.sections') as { h: string, p: string[] }[]
  for (const section of sections ?? []) {
    out.push(`## ${section.h}`, '')
    for (const paragraph of section.p) out.push(fill(paragraph, params), '')
  }
  return out.join('\n')
}

export function statisticsMarkdown(report: StatisticsReport, locale: Locale, site: string): string {
  const withheld = fill(msg(locale, 'stats.withheld'), { min: report.min_count })
  const n = (value: number | null | undefined) => (value === null || value === undefined ? withheld : String(value))
  const known = (...values: (number | null | undefined)[]) => values.every(v => v !== null && v !== undefined)
  const current = report.current
  const out = [`# ${msg(locale, 'stats.title')}`, '', `> ${msg(locale, 'stats.lede')}`, '']
  if (current) {
    const days = (Date.parse(current.period.end) - Date.parse(current.period.start)) / 86_400_000 + 1
    const periodKey = current.period.kind === 'rolling_30d' && days < 30 ? 'stats.periodSince' : 'stats.period'
    out.push(fill(msg(locale, periodKey), { start: current.period.start, end: current.period.end }), '')
    if (known(current.readers_out, current.visitors)) {
      out.push(fill(msg(locale, 'stats.headline'), { readers: n(current.readers_out), visitors: n(current.visitors) }), '')
    }
    out.push(
      ...figures(locale, 'stats.funnelTitle', 'stats.unitPeople', 'stats.funnelHint',
        current.funnel.map(step => `- ${n(step.visitors)} ${msg(locale, `stats.funnel.${step.step}`)}`)),
      '',
      ...figures(locale, 'stats.outletsTitle', 'stats.unitArticles', 'stats.outletsHint',
        current.outlets.map(row => `- [${row.outlet.name}](${site}/${locale}/outlet/${row.outlet.slug}.md): ${n(row.clicks)}`
          + (row.readers != null ? ` ${fill(msg(locale, 'stats.readers'), { n: row.readers })}` : ''))),
      ...(known(current.clicks_paywalled) ? ['', fill(msg(locale, 'stats.paywalled'), { n: n(current.clicks_paywalled) })] : []),
      '', `## ${msg(locale, 'stats.bordersTitle')}`, '',
      ...(known(current.clicks_cross_language, current.clicks)
        ? [fill(msg(locale, 'stats.cross'), { n: n(current.clicks_cross_language), total: n(current.clicks) }), '']
        : []),
      ...figures(locale, 'stats.zoneTitle', 'stats.unitArticles', 'stats.zoneHint',
        (['left', 'centre', 'right', 'unmeasured'] as const).map(zone =>
          `- ${msg(locale, zone === 'unmeasured' ? 'spectrum.unmeasured' : `coverage.${zone}`)}: ${n(current.clicks_by_zone[zone])}`)),
      '',
      ...figures(locale, 'stats.languageTitle', 'stats.unitPeople', 'stats.languageHint',
        LANGUAGES.map(code => `- ${msg(locale, `stats.lang.${code}`)}: ${n(current.visitors_by_language[code])}`))
    )
    if (report.months.length) {
      out.push('', `## ${msg(locale, 'stats.monthsTitle')}`, '',
        `| ${msg(locale, 'stats.month')} | ${msg(locale, 'stats.colVisitors')} | ${msg(locale, 'stats.colReadersOut')} | ${msg(locale, 'stats.colArticles')} |`,
        '|---|---:|---:|---:|',
        ...report.months.map(m => `| ${m.period.start.slice(0, 7)} | ${n(m.visitors)} | ${n(m.readers_out)} | ${n(m.clicks)} |`))
    }
  } else {
    out.push(msg(locale, 'stats.empty'))
  }
  out.push('', `## ${msg(locale, 'stats.howTitle')}`, '',
    msg(locale, 'stats.howCount'), '',
    fill(msg(locale, 'stats.howWithheld'), { min: report.min_count, withheld }), '')
  return out.join('\n')
}

// --- the archive -------------------------------------------------------------

function storyCount(locale: Locale, n: number): string {
  return fill(msg(locale, 'home.storyCount'), { n: archiveFormat(locale).number(n) }, n)
}

function monthCount(locale: Locale, month: ArchiveMonth): string {
  const days = fill(msg(locale, 'archive.onDays'), { n: month.days.length }, month.days.length)
  return `${storyCount(locale, month.storyCount)} ${days}`
}

/** One day as a link to its Markdown twin, with its count: the list both month and overview print. */
function dayLine(locale: Locale, site: string, day: ArchiveDay): string {
  const at = parseIsoDay(day.date)!
  const name = standalone(archiveFormat(locale).weekdayDayMonth(at))
  return `- [${name}](${site}/${locale}${dayPath(at)}.md) · ${storyCount(locale, day.story_count)}`
}

/** A label and what it names; French sets its colon off with a space. */
function labelled(locale: Locale, label: string, value: string): string {
  return `${label}${locale === 'fr' ? ' :' : ':'} ${value}`
}

function monthLink(locale: Locale, site: string, month: CalendarMonth): string {
  return `[${standalone(archiveFormat(locale).monthYear(month))}](${site}/${locale}${monthPath(month)}.md)`
}

export function archiveIndexMarkdown(days: ArchiveDay[], locale: Locale, site: string): string {
  const f = archiveFormat(locale)
  const years = archiveYears(days)
  const total = years.reduce((sum, year) => sum + year.storyCount, 0)
  const first = firstDay(days)
  const out = [`# ${msg(locale, 'archive.heading')}`, '']
  if (first) {
    out.push(`> ${fill(msg(locale, 'archive.lede'), { n: f.number(total), first: f.date(parseIsoDay(first)!) }, total)}`, '')
  }
  for (const year of years) {
    out.push(`## ${year.year} · ${storyCount(locale, year.storyCount)}`, '')
    for (const month of year.months) {
      out.push(`### ${monthLink(locale, site, month)} · ${storyCount(locale, month.storyCount)}`, '')
      out.push(...month.days.map(day => dayLine(locale, site, day)), '')
    }
  }
  return [...out, ...footer(locale)].join('\n')
}

/** The month's page, or null when it has no stories, which the HTML page answers with a 404. */
export function archiveMonthMarkdown(days: ArchiveDay[], wanted: CalendarMonth, locale: Locale, site: string): string | null {
  const months = archiveMonths(days)
  const month = findMonth(months, wanted)
  if (!month) return null
  const { previous, next } = neighbourMonths(months, month)
  const steps = [
    previous ? `← ${labelled(locale, msg(locale, 'archive.previousMonth'), monthLink(locale, site, previous))}` : null,
    next ? `${labelled(locale, msg(locale, 'archive.nextMonth'), monthLink(locale, site, next))} →` : null
  ].filter(Boolean)
  return [
    `# ${standalone(archiveFormat(locale).monthYear(month))}`,
    '',
    `> ${monthCount(locale, month)} · [${msg(locale, 'archive.title')}](${site}/${locale}${ARCHIVE_PATH}.md)`,
    '',
    ...(steps.length ? [steps.join(' · '), ''] : []),
    `## ${msg(locale, 'archive.days')}`,
    '',
    ...month.days.map(day => dayLine(locale, site, day)),
    ...footer(locale)
  ].join('\n')
}

export function archiveDayMarkdown(page: ArchiveDayPage, locale: Locale, site: string): string {
  const f = archiveFormat(locale)
  const day = parseIsoDay(page.date)!
  const link = (date: string | null | undefined) => {
    const other = date ? parseIsoDay(date) : null
    return other ? `[${standalone(f.full(other))}](${site}/${locale}${dayPath(other)}.md)` : null
  }
  const previous = link(page.previous_date)
  const next = link(page.next_date)
  const steps = [
    previous ? `← ${labelled(locale, msg(locale, 'archive.previousDay'), previous)}` : null,
    next ? `${labelled(locale, msg(locale, 'archive.nextDay'), next)} →` : null
  ].filter(Boolean)
  const stories = page.items.map((story) => {
    const time = story.first_published_at ? `${f.clock(story.first_published_at)} · ` : ''
    const newsrooms = fill(msg(locale, 'story.newsroomCount'), { n: story.newsroom_count }, story.newsroom_count)
    return `- ${time}[${story.title}](${site}/${locale}/story/${story.slug}.md) · ${newsrooms}`
  })
  return [
    `# ${standalone(f.full(day))}`,
    '',
    `> ${fill(msg(locale, 'archive.dayLede'), { n: f.number(page.items.length) }, page.items.length)} · [${msg(locale, 'archive.title')}](${site}/${locale}${ARCHIVE_PATH}.md) · ${monthLink(locale, site, day)}`,
    '',
    ...(steps.length ? [steps.join(' · '), ''] : []),
    ...stories,
    ...footer(locale)
  ].join('\n')
}
