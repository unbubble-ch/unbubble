import { formatLean, spectrumModel } from '#shared/domain/spectrum'
import type { MethodologyReport, OutletRead } from '~/client'

/**
 * The figures the methodology pages interpolate into their prose, derived once
 * from the live report and the outlet list so the short trilingual page and
 * the German paper can never disagree with each other -- or with the system.
 *
 * Two of them are sentences rather than numbers. `review` is the publication
 * policy in force: with a review model configured and auto-publish on, a
 * second model triages every synthesis; otherwise a person reads each one.
 * The pages used to state one of the two as a fact, and the fact had changed.
 * `leftTitles` / `rightTitles` name the measured titles on each side of the
 * cut with their fög value, which replaces a hand-typed list that had drifted
 * from the seeds by three points on two titles.
 */
export function useMethodologyFigures(
  report: Ref<MethodologyReport | null | undefined>,
  outlets: Ref<OutletRead[] | null | undefined>
) {
  const { t } = useI18n()

  /** Measured titles on one side of the cut, one per newsroom, most extreme first. */
  function titlesOn(side: 'left' | 'right'): string {
    const model = spectrumModel(outlets.value ?? [])
    const points = model.bins
      .flatMap(bin => bin.points)
      .filter(p => (side === 'left' ? (p.value ?? 0) <= model.leftMax : (p.value ?? 0) >= model.rightMin))
      .sort((a, b) => (side === 'left' ? (a.value ?? 0) - (b.value ?? 0) : (b.value ?? 0) - (a.value ?? 0)))
    if (!points.length) return t('methodology.noneOnSide')
    return points.map(p => `${p.name} (${formatLean(p.value ?? 0)})`).join(', ')
  }

  /**
   * How the tracked titles split between "a study measured this" and "we say
   * so ourselves, side only". Read off the same model the spectrum figure
   * draws, so the prose cannot claim a different split from the picture next
   * to it -- which it did, until a test reader pointed at both at once. The
   * model counts newsrooms, so a second masthead from a newsroom that already
   * has a mark (Blick Romandie beside Blick) is not counted twice.
   */
  const spectrumCounts = computed(() => {
    const model = spectrumModel(outlets.value ?? [])
    const editorial = model.editorial
    return {
      measuredCount: model.measuredCount,
      editorialCount: editorial.left.length + editorial.centre.length + editorial.right.length,
      editorialLeftCount: editorial.left.length,
      newsroomsOnAxis: model.measuredCount
        + editorial.left.length + editorial.centre.length + editorial.right.length
    }
  })

  const triage = computed(() => {
    const synthesis = report.value?.parameters.synthesis
    return Boolean(synthesis?.model_review && synthesis?.auto_publish)
  })

  const figures = computed(() => {
    const p = report.value?.parameters
    const corpus = report.value?.corpus
    const guardrails = report.value?.guardrails
    const tri = report.value?.triage
    return {
      outlets: corpus?.outlets?.outlets_active ?? '…',
      newsrooms: corpus?.outlets?.newsrooms ?? '…',
      owners: corpus?.outlets?.owners ?? '…',
      retentionDays: p?.ingestion.article_retention_days ?? '…',
      teaserChars: p?.ingestion.teaser_max_chars ?? '…',
      userAgent: p?.ingestion.user_agent ?? 'UnbubbleBot',
      leanCut: p?.frontpage.lean_right_min ?? '…',
      leftTitles: titlesOn('left'),
      rightTitles: titlesOn('right'),
      ...spectrumCounts.value,
      minNewsrooms: p?.story_gate.min_newsrooms ?? '…',
      oneSidedMinNewsrooms: p?.story_gate.one_sided_min_newsrooms ?? '…',
      modelExtraction: p?.synthesis.model_extraction ?? '…',
      modelSynthesis: p?.synthesis.model_synthesis ?? '…',
      modelReview: p?.synthesis.model_review ?? '…',
      quoteMaxWords: p?.synthesis.quote_max_words ?? '…',
      perspectiveMaxPieces: p?.synthesis.perspective_max_pieces ?? '…',
      guardrailDays: guardrails?.window_days ?? '…',
      guardrailChecked: guardrails?.syntheses_checked ?? '…',
      guardrailFailures: guardrails?.total_failures ?? '…',
      triageDays: tri?.window_days ?? '…',
      triageApproved: tri?.approved ?? '…',
      triageRaised: tri?.raised ?? '…',
      raiseRate: tri ? Math.round((tri.raise_rate ?? 0) * 100) : '…',
      storiesPublished: corpus?.stories?.published ?? '…',
      storiesServed: corpus?.stories?.served ?? '…',
      synthesesPublished: corpus?.syntheses?.published ?? '…',
      synthesesDraft: corpus?.syntheses?.draft ?? '…',
      synthesesRejected: corpus?.syntheses?.rejected ?? '…'
    }
  })

  return { figures, triage }
}
