<script setup lang="ts">
import { swissDateFormat } from '#shared/domain/locales'
import type { EmbeddingMap, MethodologyReport, OutletRead, RelationshipSample } from '~/client'

/**
 * The long explanation of how unbubble works, in all three locales as of
 * 2026-09-10 (French and Italian were translated from the German original;
 * `methodik.vue` renders this component unconditionally now).
 *
 * Rewritten 2026-09-07 for the reader who clicks "Methodik" out of curiosity
 * rather than for a reviewer. It used to be shaped like a paper (abstract,
 * related work, numbered method) and to open with a paragraph about its own
 * transparency; both were about us. It now follows what a curious reader wants
 * to know, in the order they ask: what this is, where the articles come from,
 * where the political labels come from, how two articles about one event find
 * each other, when that becomes a story, who writes the comparison, what we
 * check, how the front page is filled, and what the whole thing cannot do.
 *
 * Every threshold and model name still comes from the running system, and the
 * exact values live in one compact block at the end rather than inside the
 * prose. Two figures are dated samples (the article space and the pair scores
 * both need Qdrant vectors, which only `unbubble_pipeline.export_relationships`
 * reads); those two state their sampling date, the rest state nothing, because
 * the page already carries one date at the top.
 *
 * One interpolation trap: `rt(t(key), params)` silently drops the placeholders
 * (it interpolates a compiled message, not a resolved string), which is why
 * captions use `t(key, params)` and only the `tm()` arrays go through `rt()`.
 *
 * Rewritten again 2026-09-10, plainer still. The standalone "Wo Verzerrung
 * entsteht" section is gone -- its ground is now covered inline by the
 * sections it used to summarise -- and "Der Vergleichstext" / "Die Prüfung"
 * merged into one section (`paper.text`), since the new copy treats writing
 * and checking as one argument rather than two. `paper.text.p` now runs
 * through `reviewAware()`, the same helper `paper.grenzen.p` already used.
 *
 * The four API calls belong to `methodik.vue`, not here. A component that
 * fetches is a component that cannot be rendered anywhere else, cannot be
 * tested without a live API, and hides four network round-trips behind one tag
 * in a page that otherwise reads as static -- and this was the only one on the
 * site that did. Everything arrives as props; `undefined` is the honest loading
 * state, and every figure here already draws a placeholder for it.
 */
const props = defineProps<{
  report?: MethodologyReport | null
  outlets?: OutletRead[] | null
  embeddingMap?: EmbeddingMap | null
  pairs?: RelationshipSample | null
}>()

const { t, tm, rt, locale } = useI18n()
const localePath = useLocalePath()

const data = computed(() => props.report)
const outlets = computed(() => props.outlets)
const embeddingMap = computed(() => props.embeddingMap)
const pairRelationships = computed(() => props.pairs)

const { figures, triage } = useMethodologyFigures(data, outlets)

// Swiss locale variants, one per site language, so a French or Italian
// reader gets their own date order rather than a German one.
const dateFormatter = computed(() =>
  swissDateFormat(locale.value, { dateStyle: 'medium', timeStyle: 'short' })
)
const sampleFormatter = computed(() => swissDateFormat(locale.value, { dateStyle: 'medium' }))
const generatedAt = computed(() => (data.value ? dateFormatter.value.format(new Date(data.value.generated_at)) : null))

/**
 * Whether the closed checks and the pair scores come from a decision model
 * (docs/decisions/0035) or from the language model and the cross-encoder. Read
 * from the running configuration, like every other value on this page.
 */
const decisionModel = computed(() => data.value?.parameters.clustering.decision_model ?? null)
const checkerKind = computed(() => (decisionModel.value ? 'jev' : 'llm'))
const jevPairs = computed(() => data.value?.parameters.clustering.pair_scorer === 'decision_model')

/**
 * Every value any paragraph or caption might interpolate, in one object.
 * `rt()` and `t()` ignore what a string does not reference, so a single bundle
 * costs nothing and saves the template from knowing which section needs which
 * number.
 */
const params = computed<Record<string, string | number>>(() => {
  const p = data.value?.parameters
  const corpus = data.value?.corpus
  const fp = p?.frontpage
  const dash = '…'
  return {
    ...figures.value,
    articles24h: corpus?.articles_last_24h ?? dash,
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
    resynthesisCooldownHours: p?.synthesis.resynthesis_cooldown_hours ?? dash,
    resynthesisCooldownFirstDayHours: p?.synthesis.resynthesis_cooldown_first_day_hours ?? dash,
    resynthesisFirstDayHours: p?.synthesis.resynthesis_first_day_hours ?? dash,
    debateMinNewsrooms: p?.debates.min_newsrooms ?? dash,
    debateWindowDays: p?.debates.window_days ?? dash,
    debateOpenDays: p?.debates.open_days ?? dash,
    debateMaxAgeDays: p?.debates.max_age_days ?? dash,
    debateTopicMin: p?.debates.topic_min?.toFixed(2) ?? dash,
    commentaryWindowDays: p?.commentary.window_days ?? dash,
    commentaryTopicMin: p?.commentary.topic_min?.toFixed(2) ?? dash,
    commentaryPerStory: p?.commentary.per_story ?? dash,
    commentaryStoriesPerArticle: p?.commentary.stories_per_article ?? dash,
    revisionRounds: p?.synthesis.revision_rounds ?? dash,
    storyCap: fp?.story_cap ?? dash,
    classifierModel: p?.debates.classifier_model ?? dash,
    classifierLeadChars: p?.debates.classifier_lead_chars ?? dash,
    maxAgeHours: fp ? Math.round(fp.max_age_hours) : dash,
    scarceMaxAgeDays: fp ? Math.round(fp.scarce_max_age_days) : dash,
    minNewsrooms: p?.story_gate.min_newsrooms ?? dash,
    halfLife: fp ? Math.round(fp.recency_half_life_hours) : dash,
    reachFull: fp?.reach_full_at ?? dash,
    leadMaxAgeHours: fp ? Math.round(fp.lead_max_age_hours) : dash,
    blindSpotFloor: fp?.blind_spot_floor ?? dash,
    sectionCount: fp?.section_count ?? dash,
    decisionModel: p?.clustering.decision_model ?? dash,
    kindMinConfidence: p?.clustering.kind_min_confidence?.toFixed(1) ?? dash,
    checksModel: p?.clustering.decision_model ?? p?.synthesis.model_extraction ?? dash,
    // Who reads a group, a new report beside a story, and whose verdict links
    // two stories: one phrase per language with its article, so a paragraph
    // reads right whichever model is configured.
    checker: t(`paper.checker.${checkerKind.value}.a`),
    Checker: t(`paper.checker.${checkerKind.value}.A`),
    checkerOf: t(`paper.checker.${checkerKind.value}.of`)
  }
})

/** A paragraph that reads `{review}` becomes the sentence for the policy in force. */
function reviewAware(paragraph: string, prefix: string): string {
  if (paragraph === '{review}') {
    return t(`${prefix}.${triage.value ? 'reviewTriage' : 'reviewHuman'}`, params.value)
  }
  return rt(paragraph, params.value)
}

/** The sport rule is a switch, so the sentence about it only stands while it is on. */
const sportFiltered = computed(() => data.value?.parameters.story_gate.sport_filtered === true)

interface TocItem { id: string, label: string }
const tocItems = computed<TocItem[]>(() =>
  (tm('paper.toc.items') as unknown[]).map((raw) => {
    const item = raw as { id: unknown, label: unknown }
    return { id: rt(item.id as string), label: rt(item.label as string) }
  })
)

interface PipelineStep { title: string, detail: string, note?: string }
const pipelineSteps = computed<PipelineStep[]>(() =>
  (tm('paper.prinzip.steps') as unknown[]).map((raw) => {
    const step = raw as { title: unknown, detail: unknown, note?: unknown }
    return {
      title: rt(step.title as string),
      detail: rt(step.detail as string, params.value),
      note: step.note ? rt(step.note as string, params.value) : undefined
    }
  })
)

interface Reference { label: string, url: string }
const references = computed<Reference[]>(() =>
  (tm('paper.references.items') as unknown[]).map((raw) => {
    const item = raw as { label: unknown, url: unknown }
    return { label: rt(item.label as string), url: rt(item.url as string) }
  })
)

/**
 * When the figure below was drawn. A sample that arrived without a date is a
 * different thing from one that has not arrived yet, and the caption says so
 * rather than leaving the reader with a chart of unknown vintage.
 */
function sampledAt(sample: { generated_at?: string | null } | null | undefined): string {
  if (!sample) return t('paper.stats.loading')
  if (!sample.generated_at) return t('paper.stats.noSample')
  return t('paper.stats.sampleDate', { date: sampleFormatter.value.format(new Date(sample.generated_at)) })
}

const embeddingSampledAt = computed(() => sampledAt(embeddingMap.value))
const pairsSampledAt = computed(() => sampledAt(pairRelationships.value))

/**
 * The technical block: label and value per row, in reading order. The two
 * language-model slots are usually filled by the same model, and naming it
 * twice in one line reads like a mistake, so that row collapses when they
 * match.
 */
const techRows = computed(() => {
  const synthesis = data.value?.parameters.synthesis
  const allSameModel = Boolean(
    synthesis
    && synthesis.model_extraction === synthesis.model_synthesis
    && synthesis.model_synthesis === synthesis.model_review
  )
  return (['embedding', 'reranker', 'similarityThreshold', 'rerankThreshold', 'tracking', 'checks', 'llm', 'gate', 'commentary', 'debates', 'classifier', 'revision', 'resynthesis', 'cut', 'quote',
    'retention', 'teaser', 'crawler', 'frontpage', 'relevanceHalfLife', 'relevanceReach', 'sections'] as const)
    .map((key) => {
      const pairRow = key === 'reranker' || key === 'rerankThreshold'
      let suffix = 'Value'
      if (key === 'llm' && allSameModel) suffix = 'ValueSame'
      if (key === 'classifier' && decisionModel.value) suffix = 'ValueJev'
      return {
        key,
        label: t(`paper.technik.rows.${key}${pairRow && jevPairs.value ? 'Jev' : ''}`),
        value: t(`paper.technik.rows.${key}${suffix}`, params.value)
      }
    })
})
</script>

<template>
  <div class="grid gap-10 lg:grid-cols-[14rem_1fr]">
    <PaperTOC
      class="hidden lg:block"
      :heading="t('paper.toc.heading')"
      :items="tocItems"
    />

    <div class="min-w-0 space-y-14">
      <header class="space-y-3">
        <p class="eyebrow">
          {{ t('paper.eyebrow') }}
        </p>
        <h1 class="headline text-3xl sm:text-4xl">
          {{ t('paper.title') }}
        </h1>
        <p class="prose-serif max-w-2xl text-lg text-muted">
          {{ t('paper.subtitle') }}
        </p>
        <p
          v-if="generatedAt"
          class="eyebrow"
        >
          {{ t('paper.generatedAt', { date: generatedAt }) }}
        </p>
      </header>

      <section
        v-if="data"
        class="grid grid-cols-2 gap-3 sm:grid-cols-4"
      >
        <PaperNumber
          :value="data.corpus?.outlets?.outlets_active ?? '…'"
          :label="t('paper.stats.outlets')"
        />
        <PaperNumber
          :value="data.corpus?.outlets?.newsrooms ?? '…'"
          :label="t('paper.stats.newsrooms')"
        />
        <PaperNumber
          :value="data.corpus?.outlets?.owners ?? '…'"
          :label="t('paper.stats.owners')"
        />
        <PaperNumber
          :value="data.corpus?.articles_last_24h ?? '…'"
          :label="t('paper.stats.articles24h')"
        />
      </section>

      <!-- Das Prinzip, with the pipeline figure the rest of the page unpacks. -->
      <section
        id="prinzip"
        class="section-bar space-y-4 pt-3 scroll-mt-24"
      >
        <h2 class="section-tag">
          {{ t('paper.prinzip.title') }}
        </h2>
        <p
          v-for="(paragraph, i) in (tm('paper.prinzip.p') as string[])"
          :key="i"
          class="leading-relaxed text-default"
        >
          {{ rt(paragraph, params) }}
        </p>

        <PaperFigure :caption="t('paper.prinzip.figureCaption')">
          <PaperPipeline :steps="pipelineSteps" />
        </PaperFigure>
      </section>

      <!-- Die Quellen -->
      <section
        id="quellen"
        class="section-bar space-y-4 pt-3 scroll-mt-24"
      >
        <h2 class="section-tag">
          {{ t('paper.quellen.title') }}
        </h2>
        <p
          v-for="(paragraph, i) in (tm('paper.quellen.p') as string[])"
          :key="i"
          class="leading-relaxed text-default"
        >
          {{ rt(paragraph, params) }}
        </p>
        <p>
          <ULink
            :to="localePath('/outlet')"
            class="underline"
          >{{ t('paper.quellen.outletsLink', params) }}</ULink>
        </p>
      </section>

      <!-- Politische Einordnung und Qualität -->
      <section
        id="einstufungen"
        class="section-bar space-y-4 pt-3 scroll-mt-24"
      >
        <h2 class="section-tag">
          {{ t('paper.einstufungen.title') }}
        </h2>
        <p
          v-for="(paragraph, i) in (tm('paper.einstufungen.p') as string[])"
          :key="i"
          class="leading-relaxed text-default"
        >
          {{ rt(paragraph, params) }}
        </p>

        <PaperFigure :caption="t('paper.einstufungen.figureCaption')">
          <MethodikSpectrum :outlets="outlets" />
        </PaperFigure>
      </section>

      <!-- Dasselbe Ereignis erkennen: the two figures sit inside the argument,
           after the paragraph that says what to look for in each. -->
      <section
        id="ereignis"
        class="section-bar space-y-4 pt-3 scroll-mt-24"
      >
        <h2 class="section-tag">
          {{ t('paper.ereignis.title') }}
        </h2>

        <template
          v-for="(paragraph, i) in (tm('paper.ereignis.p') as string[])"
          :key="i"
        >
          <p class="leading-relaxed text-default">
            {{ rt(paragraph, params) }}
          </p>

          <PaperFigure
            v-if="i === 0"
            :caption="t('paper.ereignis.spaceCaption', params)"
            :source="embeddingSampledAt"
          >
            <EmbeddingScatter :points="embeddingMap?.points" />
          </PaperFigure>

          <PaperFigure
            v-if="i === 1"
            :caption="t('paper.ereignis.pairsCaption', params)"
            :source="pairsSampledAt"
          >
            <RelationshipScatter
              :pairs="pairRelationships?.pairs"
              :cosine-threshold="data?.parameters.clustering.similarity_threshold"
              :reranker-threshold="data?.parameters.clustering.rerank_threshold"
            />
          </PaperFigure>
        </template>

        <p
          v-if="decisionModel"
          class="leading-relaxed text-default"
        >
          {{ t('paper.ereignis.jevNote', params) }}
        </p>
      </section>

      <!-- Schwellen für Storys -->
      <section
        id="story"
        class="section-bar space-y-4 pt-3 scroll-mt-24"
      >
        <h2 class="section-tag">
          {{ t('paper.story.title') }}
        </h2>
        <p
          v-for="(paragraph, i) in (tm('paper.story.p') as string[])"
          :key="i"
          class="leading-relaxed text-default"
        >
          {{ rt(paragraph, params) }}
        </p>
        <p
          v-if="sportFiltered"
          class="leading-relaxed text-default"
        >
          {{ t('paper.story.sport') }}
        </p>
      </section>

      <!-- Vergleichstext und Prüfung: writing and checking used to be two
           sections; merged 2026-09-10 because the new copy treats them as one
           argument (how it's written is why the checks look the way they do). -->
      <section
        id="text"
        class="section-bar space-y-4 pt-3 scroll-mt-24"
      >
        <h2 class="section-tag">
          {{ t('paper.text.title') }}
        </h2>
        <p
          v-for="(paragraph, i) in (tm('paper.text.p') as string[])"
          :key="i"
          class="leading-relaxed text-default"
        >
          {{ reviewAware(paragraph, 'paper.text') }}
        </p>
      </section>

      <!-- Die Startseite -->
      <section
        id="startseite"
        class="section-bar space-y-4 pt-3 scroll-mt-24"
      >
        <h2 class="section-tag">
          {{ t('paper.startseite.title') }}
        </h2>
        <p
          v-for="(paragraph, i) in (tm('paper.startseite.p') as string[])"
          :key="i"
          class="leading-relaxed text-default"
        >
          {{ rt(paragraph, params) }}
        </p>
      </section>

      <!-- Ähnliche Angebote. The scorecard against three of them was dropped
           on 2026-09-07: they are neighbouring products rather than
           competitors, and a table unbubble wins four to nil reads as an
           advertisement on the page that exists to be checkable. -->
      <section
        id="andere"
        class="section-bar space-y-4 pt-3 scroll-mt-24"
      >
        <h2 class="section-tag">
          {{ t('paper.andere.title') }}
        </h2>
        <p
          v-for="(paragraph, i) in (tm('paper.andere.p') as string[])"
          :key="i"
          class="leading-relaxed text-default"
        >
          {{ rt(paragraph, params) }}
        </p>
      </section>

      <!-- Grenzen -->
      <section
        id="grenzen"
        class="section-bar space-y-4 pt-3 scroll-mt-24"
      >
        <h2 class="section-tag">
          {{ t('paper.grenzen.title') }}
        </h2>
        <p
          v-for="(paragraph, i) in (tm('paper.grenzen.p') as string[])"
          :key="i"
          class="leading-relaxed text-default"
        >
          {{ reviewAware(paragraph, 'paper.grenzen') }}
        </p>
      </section>

      <!-- Was als Nächstes kommt -->
      <section
        id="weiter"
        class="section-bar space-y-4 pt-3 scroll-mt-24"
      >
        <h2 class="section-tag">
          {{ t('paper.weiter.title') }}
        </h2>
        <p
          v-for="(paragraph, i) in (tm('paper.weiter.p') as string[])"
          :key="i"
          class="leading-relaxed text-default"
        >
          {{ rt(paragraph, params) }}
        </p>
      </section>

      <!-- Wer dahintersteht: who runs this, who pays for it, and that no
           publisher has agreed to any of it yet. The test reader put all three
           in its list of unanswered questions, and the third is the kind of
           thing this page loses its point by omitting. -->
      <section
        id="wer"
        class="section-bar space-y-4 pt-3 scroll-mt-24"
      >
        <h2 class="section-tag">
          {{ t('paper.wer.title') }}
        </h2>
        <p
          v-for="(paragraph, i) in (tm('paper.wer.p') as string[])"
          :key="i"
          class="leading-relaxed text-default"
        >
          {{ rt(paragraph, params) }}
        </p>
        <p>
          <ULink
            to="https://souverana.ch/ueber/"
            target="_blank"
            rel="noopener"
            class="underline"
          >{{ t('paper.wer.personLink') }}</ULink>
        </p>
      </section>

      <!-- Technische Angaben: the numbers the prose deliberately leaves out. -->
      <section
        id="technik"
        class="section-bar space-y-4 pt-3 scroll-mt-24"
      >
        <h2 class="section-tag">
          {{ t('paper.technik.title') }}
        </h2>
        <p class="text-sm text-muted">
          {{ t('paper.technik.intro') }}
        </p>
        <dl class="text-sm">
          <div
            v-for="row in techRows"
            :key="row.key"
            class="grid gap-x-6 gap-y-1 border-t border-default/60 py-2 sm:grid-cols-[14rem_1fr]"
          >
            <dt class="text-muted">
              {{ row.label }}
            </dt>
            <dd class="min-w-0 break-words">
              {{ row.value }}
            </dd>
          </div>
        </dl>
      </section>

      <!-- Studien und Quellen -->
      <section
        id="literatur"
        class="section-bar space-y-4 pt-3 scroll-mt-24"
      >
        <h2 class="section-tag">
          {{ t('paper.references.title') }}
        </h2>
        <ol class="space-y-1.5 text-sm">
          <li
            v-for="reference in references"
            :key="reference.url"
          >
            <ULink
              :to="reference.url"
              target="_blank"
              rel="noopener"
              class="underline"
            >{{ reference.label }}</ULink>
          </li>
        </ol>
      </section>
    </div>
  </div>
</template>
