<script setup lang="ts">
import { getEmbeddingMapQuery, getMethodologyReportQuery, getPairRelationshipsQuery, listOutletsQuery } from '~/client/@pinia/colada.gen'
import regions from '~/assets/geo/language-regions.json'
/**
 * The credibility surface (docs/product.md 8.3). It exists to answer, in the
 * reader's own language, "who are you to call NZZ right-leaning" — the answer
 * being that we do not, the study does, and here is which study.
 *
 * The long version (`MethodikPaper`) renders in all three locales as of
 * 2026-09-10, once the German original was translated. Before that, French and
 * Italian showed a short trilingual fallback (`methodology.*`); that content
 * is left in the locale files unused rather than deleted, in case it is ever
 * needed again. The route is identical in all three locales, so nothing in
 * navigation, the footer or the sitemap needs to change.
 */
const { t } = useI18n()

/*
 * The paper's four inputs, fetched here so the component that renders them
 * stays a rendering: the live parameters, the outlet list its spectrum figure
 * draws, and the two dated samples (article space, pair scores) that need
 * Qdrant vectors. Four independent queries rather than one endpoint, because
 * three of them are also read by other pages and share a cache entry with them.
 */
const { data: report } = useQuery(() => transportIndependentQuery(getMethodologyReportQuery()))
const { data: outlets } = useQuery(() => transportIndependentQuery(listOutletsQuery()))
const { data: embeddingMap } = useQuery(() => transportIndependentQuery(getEmbeddingMapQuery()))
const { data: pairs } = useQuery(() => transportIndependentQuery(getPairRelationshipsQuery()))

/**
 * The map's base is public domain, so this credit is a courtesy rather than an
 * obligation — `attribution.required` says which, and the voluntary sentence
 * disappears by itself if the base map is ever swapped for a licensed one.
 * Read straight off the generated asset so the credit cannot drift away from
 * the geometry it belongs to.
 */
const attribution = regions.attribution

/** Kept out of the template because a newline there would put a space in
    front of the full stop, and the linter insists on the newline. */
const licenceSuffix = computed(() =>
  attribution.required ? '.' : ` ${t('methodology.mapCredit.voluntary')}`
)

useSeoMeta({
  title: () => t('paper.title'),
  description: () => t('paper.subtitle')
})
</script>

<template>
  <UContainer class="py-10 space-y-10">
    <MethodikPaper
      :report="report"
      :outlets="outlets"
      :embedding-map="embeddingMap"
      :pairs="pairs"
    />

    <!-- The map is explained inside the paper's chapter on the front page, so
         the courtesy credit belongs here too. The empty first column lines it
         up with the paper's text rather than with its table of contents. -->
    <section class="border-t border-default pt-6 lg:grid lg:grid-cols-[14rem_1fr] lg:gap-10">
      <div class="hidden lg:block" />
      <div class="space-y-2">
        <h2 class="text-sm font-semibold">
          {{ $t('methodology.mapCredit.h') }}
        </h2>
        <p class="text-sm leading-relaxed text-muted">
          {{ $t('methodology.mapCredit.body', { title: attribution.title, author: attribution.author }) }}
          <ULink
            :to="attribution.licence_url"
            target="_blank"
            rel="license noopener"
            class="underline"
          >{{ $t('methodology.mapCredit.licence') }}</ULink>{{ licenceSuffix }}
          {{ $t('methodology.mapCredit.changes') }}
          <ULink
            :to="attribution.source"
            target="_blank"
            rel="noopener"
            class="underline"
          >{{ $t('methodology.mapCredit.sourceLink') }}</ULink>.
        </p>
      </div>
    </section>
  </UContainer>
</template>
