<script setup lang="ts">
import { embeddingMapQuery, listOutletsQuery, methodologyQuery, pairRelationshipsQuery } from '~/client/@pinia/colada.gen'

/**
 * The methodology page, as a paper: introduction, related work, method,
 * limits, future work, literature. German only for now (owner's decision,
 * 2026-08-31) -- `methodik.vue` renders this only when `locale === 'de'` and
 * falls back to the short trilingual sections everywhere else.
 *
 * "Radical transparency" is the whole premise: a reader who cannot verify a
 * bias-comparison product's own method has no way to judge what bias the
 * method introduces. So every figure below is either read live from the
 * running API (`GET /methodology`, `GET /outlets`) or, where a number is a
 * dated sample rather than something the API recomputes on every request
 * (the embedding map and the cosine/reranker relationships -- both need real
 * Qdrant vectors, which only `unbubble_pipeline.export_relationships` reads;
 * the API itself never touches Qdrant), dated and said to be so.
 *
 * §3 follows an article's whole path: sources, ratings, the embedding space,
 * the reranker, the story gate with synthesis and triage, and the front page
 * (selection, daily rotation, expiry -- the section the owner asked to be
 * written with particular care, 2026-09-02). Chapter heads use the site's
 * rubric grammar: `.section-bar` + `.section-tag`, the same marks the front
 * page teaches the reader. Endpoint names stay out of the reader-facing
 * text; "live from the running system" is the claim that matters.
 */
const { t, tm, rt } = useI18n()

const { data } = useQuery(() => methodologyQuery())
const { data: outlets } = useQuery(() => listOutletsQuery())
const { data: embeddingMap } = useQuery(() => embeddingMapQuery())
const { data: pairRelationships } = useQuery(() => pairRelationshipsQuery())

interface TocItem { id: string, label: string }
const tocItems = computed<TocItem[]>(() =>
  (tm('paper.toc.items') as unknown[]).map((raw) => {
    const item = raw as { id: unknown, label: unknown }
    return { id: rt(item.id as string), label: rt(item.label as string) }
  })
)

interface Reference { label: string, url: string }
const references = computed<Reference[]>(() =>
  (tm('paper.references.items') as unknown[]).map((raw) => {
    const item = raw as { label: unknown, url: unknown }
    return { label: rt(item.label as string), url: rt(item.url as string) }
  })
)

interface ComparisonRow { feature: string, groundNews: string, emm: string, dialog: string, unbubble: string }
const comparisonRows = computed<ComparisonRow[]>(() =>
  (tm('paper.related.gap.table.rows') as unknown[]).map((raw) => {
    const row = raw as Record<string, unknown>
    return {
      feature: rt(row.feature as string),
      groundNews: rt(row.groundNews as string),
      emm: rt(row.emm as string),
      dialog: rt(row.dialog as string),
      unbubble: rt(row.unbubble as string)
    }
  })
)

const dateFormatter = new Intl.DateTimeFormat('de-CH', { dateStyle: 'medium', timeStyle: 'short' })
const generatedAt = computed(() => (data.value ? dateFormatter.format(new Date(data.value.generated_at)) : null))

/**
 * Every number a §3 paragraph interpolates, in one place, so the paragraph
 * strings in `de.json` can name whichever of these placeholders they need
 * without this component knowing which is which -- `rt()` ignores a param a
 * string does not reference.
 */
const sourceFigures = computed(() => {
  const outlets = data.value?.corpus?.outlets
  const ingestion = data.value?.parameters.ingestion
  return {
    outlets: outlets?.outlets_active ?? '…',
    newsrooms: outlets?.newsrooms ?? '…',
    owners: outlets?.owners ?? '…',
    retentionDays: ingestion?.article_retention_days ?? '…',
    teaserChars: ingestion?.teaser_max_chars ?? '…'
  }
})
const leanCut = computed(() => data.value?.parameters.frontpage.lean_right_min ?? '…')

const embeddingDateFormatter = new Intl.DateTimeFormat('de-CH', { dateStyle: 'medium' })
const embeddingGeneratedAt = computed(() =>
  embeddingMap.value?.generated_at ? embeddingDateFormatter.format(new Date(embeddingMap.value.generated_at)) : null
)
const relationshipsGeneratedAt = computed(() =>
  pairRelationships.value?.generated_at
    ? embeddingDateFormatter.format(new Date(pairRelationships.value.generated_at))
    : null
)

const embeddingFigures = computed(() => {
  const embedding = data.value?.parameters.embedding
  return {
    model: embedding?.model ?? '…',
    dimensions: embedding?.dimensions ?? '…',
    bodyChars: embedding?.body_chars ?? '…'
  }
})
const embeddingCaptionParams = computed(() => ({ days: embeddingMap.value?.window_days ?? '…' }))

const clusteringFigures = computed(() => {
  const clustering = data.value?.parameters.clustering
  return {
    rerankerModel: clustering?.reranker_model ?? '…',
    cosineThreshold: clustering?.similarity_threshold?.toFixed(2) ?? '…',
    rerankThreshold: clustering?.rerank_threshold?.toFixed(2) ?? '…'
  }
})
const clusteringCaptionParams = computed(() => ({ days: pairRelationships.value?.window_days ?? '…' }))

const gateFigures = computed(() => {
  const gate = data.value?.parameters.story_gate
  return {
    minNewsrooms: gate?.min_newsrooms ?? '…',
    oneSidedMinNewsrooms: gate?.one_sided_min_newsrooms ?? '…'
  }
})

/**
 * The front-page section's numbers, live. Hours stay hours where the text
 * speaks in hours; the scarce window reads better in days, so it is divided
 * here rather than asking the prose to do arithmetic.
 */
const frontpageFigures = computed(() => {
  const fp = data.value?.parameters.frontpage
  return {
    maxAgeHours: fp ? Math.round(fp.max_age_hours) : '…',
    scarceDays: fp ? Math.round(fp.scarce_max_age_hours / 24) : '…',
    minPool: fp?.min_pool ?? '…',
    halfLife: fp ? Math.round(fp.recency_half_life_hours) : '…',
    reachFull: fp?.reach_full_at ?? '…',
    leadMaxAgeHours: fp ? Math.round(fp.lead_max_age_hours) : '…',
    blindSpotFloor: fp?.blind_spot_floor ?? '…',
    facetCount: fp?.facet_count ?? '…'
  }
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

      <!-- Live key figures. The point of putting these first is that they are
           the cheapest possible proof the rest of the page is not a snapshot:
           reload the page tomorrow and they will have moved. -->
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
      <p
        v-if="data"
        class="-mt-10 eyebrow"
      >
        {{ t('paper.stats.source') }}
      </p>

      <!-- Abstract -->
      <section
        id="abstract"
        class="section-bar space-y-4 pt-3 scroll-mt-24"
      >
        <h2 class="section-tag">
          {{ t('paper.abstract.title') }}
        </h2>
        <p
          v-for="(paragraph, i) in (tm('paper.abstract.p') as string[])"
          :key="i"
          class="prose-serif leading-relaxed text-default"
        >
          {{ rt(paragraph) }}
        </p>
      </section>

      <!-- 1. Einleitung -->
      <section
        id="einleitung"
        class="section-bar space-y-4 pt-3 scroll-mt-24"
      >
        <h2 class="section-tag">
          {{ t('paper.intro.title') }}
        </h2>
        <p
          v-for="(paragraph, i) in (tm('paper.intro.p') as string[])"
          :key="i"
          class="leading-relaxed text-default"
        >
          {{ rt(paragraph) }}
        </p>
      </section>

      <!-- 2. Verwandte Arbeiten -->
      <section
        id="verwandte-arbeiten"
        class="section-bar space-y-8 pt-3 scroll-mt-24"
      >
        <h2 class="section-tag">
          {{ t('paper.related.title') }}
        </h2>

        <div class="space-y-3">
          <h3 class="headline text-xl">
            {{ t('paper.related.research.title') }}
          </h3>
          <p
            v-for="(paragraph, i) in (tm('paper.related.research.p') as string[])"
            :key="i"
            class="leading-relaxed text-default"
          >
            {{ rt(paragraph) }}
          </p>
        </div>

        <div class="space-y-3">
          <h3 class="headline text-xl">
            {{ t('paper.related.products.title') }}
          </h3>
          <p
            v-for="(paragraph, i) in (tm('paper.related.products.p') as string[])"
            :key="i"
            class="leading-relaxed text-default"
          >
            {{ rt(paragraph) }}
          </p>
        </div>

        <div class="space-y-3">
          <h3 class="headline text-xl">
            {{ t('paper.related.gap.title') }}
          </h3>
          <p
            v-for="(paragraph, i) in (tm('paper.related.gap.p') as string[])"
            :key="i"
            class="leading-relaxed text-default"
          >
            {{ rt(paragraph) }}
          </p>

          <PaperFigure
            :caption="t('paper.related.gap.tableCaption')"
            :source="t('paper.stats.source')"
          >
            <table class="w-full min-w-[36rem] border-collapse text-sm">
              <thead>
                <tr class="border-b border-default text-left">
                  <th class="py-2 pr-4 font-medium text-muted">
                    {{ t('paper.related.gap.table.feature') }}
                  </th>
                  <th class="py-2 pr-4 font-medium text-muted">
                    Ground News
                  </th>
                  <th class="py-2 pr-4 font-medium text-muted">
                    EMM
                  </th>
                  <th class="py-2 pr-4 font-medium text-muted">
                    dialög
                  </th>
                  <th class="py-2 font-medium">
                    unbubble
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="row in comparisonRows"
                  :key="row.feature"
                  class="border-b border-default/60"
                >
                  <td class="py-2 pr-4">
                    {{ row.feature }}
                  </td>
                  <td class="py-2 pr-4 text-muted">
                    {{ row.groundNews }}
                  </td>
                  <td class="py-2 pr-4 text-muted">
                    {{ row.emm }}
                  </td>
                  <td class="py-2 pr-4 text-muted">
                    {{ row.dialog }}
                  </td>
                  <td class="py-2 font-medium">
                    {{ row.unbubble }}
                  </td>
                </tr>
              </tbody>
            </table>
          </PaperFigure>
        </div>
      </section>

      <!-- 3. Methodik -->
      <section
        id="methodik"
        class="section-bar space-y-8 pt-3 scroll-mt-24"
      >
        <div class="space-y-2">
          <h2 class="section-tag">
            {{ t('paper.methodik.title') }}
          </h2>
          <p class="text-sm text-muted">
            {{ t('paper.methodik.intro') }}
          </p>
        </div>

        <div class="space-y-3">
          <h3 class="headline text-xl">
            {{ t('paper.methodik.sources.title') }}
          </h3>
          <p
            v-for="(paragraph, i) in (tm('paper.methodik.sources.p') as string[])"
            :key="i"
            class="leading-relaxed text-default"
          >
            {{ rt(paragraph, sourceFigures) }}
          </p>
        </div>

        <div class="space-y-3">
          <h3 class="headline text-xl">
            {{ t('paper.methodik.ratings.title') }}
          </h3>
          <p
            v-for="(paragraph, i) in (tm('paper.methodik.ratings.p') as string[])"
            :key="i"
            class="leading-relaxed text-default"
          >
            {{ rt(paragraph, { leanCut }) }}
          </p>

          <PaperFigure
            :caption="t('paper.methodik.ratings.figureCaption')"
            :source="t('paper.stats.source')"
          >
            <LeanSpectrum
              :outlets="outlets"
              size="lg"
              labels
              tray
            />
          </PaperFigure>
        </div>

        <div class="space-y-3">
          <h3 class="headline text-xl">
            {{ t('paper.methodik.embedding.title') }}
          </h3>
          <p
            v-for="(paragraph, i) in (tm('paper.methodik.embedding.p') as string[])"
            :key="i"
            class="leading-relaxed text-default"
          >
            {{ rt(paragraph, embeddingFigures) }}
          </p>

          <PaperFigure
            :caption="rt(t('paper.methodik.embedding.figureCaption'), embeddingCaptionParams)"
            :source="embeddingGeneratedAt
              ? t('paper.stats.sampleDate', { date: embeddingGeneratedAt })
              : t('paper.stats.loading')"
          >
            <EmbeddingScatter :points="embeddingMap?.points" />
          </PaperFigure>
        </div>

        <div class="space-y-3">
          <h3 class="headline text-xl">
            {{ t('paper.methodik.clustering.title') }}
          </h3>
          <p
            v-for="(paragraph, i) in (tm('paper.methodik.clustering.p') as string[])"
            :key="i"
            class="leading-relaxed text-default"
          >
            {{ rt(paragraph, clusteringFigures) }}
          </p>

          <PaperFigure
            :caption="rt(t('paper.methodik.clustering.figureCaption'), clusteringCaptionParams)"
            :source="relationshipsGeneratedAt
              ? t('paper.stats.sampleDate', { date: relationshipsGeneratedAt })
              : t('paper.stats.loading')"
          >
            <RelationshipScatter
              :pairs="pairRelationships?.pairs"
              :cosine-threshold="data?.parameters.clustering.similarity_threshold"
              :reranker-threshold="data?.parameters.clustering.rerank_threshold"
            />
          </PaperFigure>
        </div>

        <div class="space-y-3">
          <h3 class="headline text-xl">
            {{ t('paper.methodik.gate.title') }}
          </h3>
          <p
            v-for="(paragraph, i) in (tm('paper.methodik.gate.p') as string[])"
            :key="i"
            class="leading-relaxed text-default"
          >
            {{ rt(paragraph, gateFigures) }}
          </p>
        </div>

        <div class="space-y-3">
          <h3 class="headline text-xl">
            {{ t('paper.methodik.frontpage.title') }}
          </h3>
          <p
            v-for="(paragraph, i) in (tm('paper.methodik.frontpage.p') as string[])"
            :key="i"
            class="leading-relaxed text-default"
          >
            {{ rt(paragraph, frontpageFigures) }}
          </p>
        </div>
      </section>

      <!-- 4. Grenzen -->
      <section
        id="grenzen"
        class="section-bar space-y-4 pt-3 scroll-mt-24"
      >
        <h2 class="section-tag">
          {{ t('paper.limits.title') }}
        </h2>
        <p
          v-for="(paragraph, i) in (tm('paper.limits.p') as string[])"
          :key="i"
          class="leading-relaxed text-default"
        >
          {{ rt(paragraph) }}
        </p>
      </section>

      <!-- 5. Zukünftige Arbeit -->
      <section
        id="zukunft"
        class="section-bar space-y-4 pt-3 scroll-mt-24"
      >
        <h2 class="section-tag">
          {{ t('paper.future.title') }}
        </h2>
        <p
          v-for="(paragraph, i) in (tm('paper.future.p') as string[])"
          :key="i"
          class="leading-relaxed text-default"
        >
          {{ rt(paragraph) }}
        </p>
      </section>

      <!-- 6. Literatur -->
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
