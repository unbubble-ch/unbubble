import type { MethodologyReport, OutletRead } from '~/client'
import { formatLean, spectrumModel } from '#shared/domain/spectrum'

/**
 * Every value the methodology prose interpolates, for the Markdown rendering.
 *
 * A server-side twin of `useMethodologyFigures` plus the paper's own `params`
 * bundle in `MethodikPaper.vue`. Duplicated rather than shared on purpose: the
 * composable is Vue-reactive and is being edited in parallel, and Nitro cannot
 * import a composable. Same field names, so a paragraph written for the page
 * interpolates here unchanged.
 */
export function methodologyFigures(
  report: MethodologyReport | null,
  outlets: OutletRead[],
  noneLabel: string
): Record<string, string | number> {
  const dash = '…'
  const p = report?.parameters
  const corpus = report?.corpus
  const guardrails = report?.guardrails
  const tri = report?.triage
  const fp = p?.frontpage
  const model = spectrumModel(outlets)

  const titlesOn = (side: 'left' | 'right') => {
    const points = model.bins
      .flatMap(bin => bin.points)
      .filter(pt => (side === 'left' ? (pt.value ?? 0) <= model.leftMax : (pt.value ?? 0) >= model.rightMin))
      .sort((a, b) => (side === 'left' ? (a.value ?? 0) - (b.value ?? 0) : (b.value ?? 0) - (a.value ?? 0)))
    return points.length ? points.map(pt => `${pt.name} (${formatLean(pt.value ?? 0)})`).join(', ') : noneLabel
  }
  const editorial = model.editorial
  const editorialCount = editorial.left.length + editorial.centre.length + editorial.right.length

  return {
    outlets: corpus?.outlets?.outlets_active ?? dash,
    newsrooms: corpus?.outlets?.newsrooms ?? dash,
    owners: corpus?.outlets?.owners ?? dash,
    articles24h: corpus?.articles_last_24h ?? dash,
    retentionDays: p?.ingestion.article_retention_days ?? dash,
    teaserChars: p?.ingestion.teaser_max_chars ?? dash,
    userAgent: p?.ingestion.user_agent ?? 'UnbubbleBot',
    leanCut: fp?.lean_right_min ?? dash,
    leftTitles: titlesOn('left'),
    rightTitles: titlesOn('right'),
    measuredCount: model.measuredCount,
    editorialCount,
    editorialLeftCount: editorial.left.length,
    newsroomsOnAxis: model.measuredCount + editorialCount,
    minNewsrooms: p?.story_gate.min_newsrooms ?? dash,
    oneSidedMinNewsrooms: p?.story_gate.one_sided_min_newsrooms ?? dash,
    modelExtraction: p?.synthesis.model_extraction ?? dash,
    modelSynthesis: p?.synthesis.model_synthesis ?? dash,
    modelReview: p?.synthesis.model_review ?? dash,
    quoteMaxWords: p?.synthesis.quote_max_words ?? dash,
    guardrailDays: guardrails?.window_days ?? dash,
    guardrailChecked: guardrails?.syntheses_checked ?? dash,
    guardrailFailures: guardrails?.total_failures ?? dash,
    triageDays: tri?.window_days ?? dash,
    triageApproved: tri?.approved ?? dash,
    triageRaised: tri?.raised ?? dash,
    raiseRate: tri ? Math.round((tri.raise_rate ?? 0) * 100) : dash,
    storiesPublished: corpus?.stories?.published ?? dash,
    storiesServed: corpus?.stories?.served ?? dash,
    synthesesPublished: corpus?.syntheses?.published ?? dash,
    synthesesDraft: corpus?.syntheses?.draft ?? dash,
    synthesesRejected: corpus?.syntheses?.rejected ?? dash,
    model: p?.embedding.model ?? dash,
    dimensions: p?.embedding.dimensions ?? dash,
    bodyChars: p?.embedding.body_chars ?? dash,
    rerankerModel: p?.clustering.reranker_model ?? dash,
    cosineThreshold: p?.clustering.similarity_threshold?.toFixed(2) ?? dash,
    rerankThreshold: p?.clustering.rerank_threshold?.toFixed(2) ?? dash,
    attachThreshold: p?.tracking.attach_threshold?.toFixed(2) ?? dash,
    openDays: p?.tracking.open_days ?? dash,
    maxAgeDays: p?.tracking.max_age_days ?? dash,
    newsCycleHours: p?.tracking.news_cycle_hours ?? dash,
    debateMinNewsrooms: p?.debates.min_newsrooms ?? dash,
    debateWindowDays: p?.debates.window_days ?? dash,
    debateOpenDays: p?.debates.open_days ?? dash,
    debateMaxAgeDays: p?.debates.max_age_days ?? dash,
    debateTopicMin: p?.debates.topic_min?.toFixed(2) ?? dash,
    classifierModel: p?.debates.classifier_model ?? dash,
    classifierLeadChars: p?.debates.classifier_lead_chars ?? dash,
    commentaryWindowDays: p?.commentary.window_days ?? dash,
    commentaryTopicMin: p?.commentary.topic_min?.toFixed(2) ?? dash,
    commentaryPerStory: p?.commentary.per_story ?? dash,
    commentaryStoriesPerArticle: p?.commentary.stories_per_article ?? dash,
    revisionRounds: p?.synthesis.revision_rounds ?? dash,
    resynthesisCooldownHours: p?.synthesis.resynthesis_cooldown_hours ?? dash,
    resynthesisCooldownFirstDayHours: p?.synthesis.resynthesis_cooldown_first_day_hours ?? dash,
    resynthesisFirstDayHours: p?.synthesis.resynthesis_first_day_hours ?? dash,
    storyCap: fp?.story_cap ?? dash,
    maxAgeHours: fp ? Math.round(fp.max_age_hours) : dash,
    scarceMaxAgeDays: fp ? Math.round(fp.scarce_max_age_days) : dash,
    halfLife: fp ? Math.round(fp.recency_half_life_hours) : dash,
    reachFull: fp?.reach_full_at ?? dash,
    leadMaxAgeHours: fp ? Math.round(fp.lead_max_age_hours) : dash,
    blindSpotFloor: fp?.blind_spot_floor ?? dash,
    sectionCount: fp?.section_count ?? dash
  }
}

export function triageInForce(report: MethodologyReport | null): boolean {
  const synthesis = report?.parameters.synthesis
  return Boolean(synthesis?.model_review && synthesis?.auto_publish)
}
