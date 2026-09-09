<script setup lang="ts">
import regions from '~/assets/geo/language-regions.json'
import { listOutletsQuery, methodologyQuery } from '~/client/@pinia/colada.gen'
/**
 * The credibility surface (CLAUDE.md 8.3). It exists to answer, in the
 * reader's own language, "who are you to call NZZ right-leaning" — the answer
 * being that we do not, the study does, and here is which study.
 *
 * German gets the long version (`MethodikPaper`), rewritten on 2026-09-07 for
 * a curious reader rather than a reviewer. French and Italian keep the short
 * trilingual sections below until the long version is translated; the route is
 * identical in all three locales, so nothing in navigation, the footer or the
 * sitemap needs to change.
 */
const { t, tm, rt, locale } = useI18n()

/**
 * The short page interpolates the same live figures as the paper: which
 * models run, how many newsrooms the gate wants, how long a full text lives,
 * which measured titles sit on each side of the cut. A methodology page that
 * names a model the pipeline stopped using is the one page on this site that
 * must never be stale, and it was.
 */
const { data: report } = useQuery(() => transportIndependentQuery(methodologyQuery()))
const { data: outlets } = useQuery(() => transportIndependentQuery(listOutletsQuery()))
const { figures, triage } = useMethodologyFigures(report, outlets)

interface Section { h: string, p: string[] }

const sections = computed<Section[]>(() =>
  (tm('methodology.sections') as unknown[]).map((raw) => {
    const section = raw as { h: unknown, p: unknown[] }
    return {
      h: rt(section.h as string),
      p: (section.p ?? []).map((paragraph) => {
        // The review sentence depends on the publication policy in force.
        if (paragraph === '{review}') {
          return t(triage.value ? 'methodology.reviewTriage' : 'methodology.reviewHuman', figures.value)
        }
        return rt(paragraph as string, figures.value)
      })
    }
  })
)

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

const isPaper = computed(() => locale.value === 'de')

useSeoMeta({
  title: () => t(isPaper.value ? 'paper.title' : 'methodology.title'),
  description: () => t(isPaper.value ? 'paper.subtitle' : 'methodology.intro')
})
</script>

<template>
  <UContainer
    v-if="isPaper"
    class="py-10 space-y-10"
  >
    <MethodikPaper />

    <!-- The map is explained inside the paper's chapter on the front page, so
         the courtesy credit belongs on this page in German too. The empty
         first column lines it up with the paper's text rather than with its
         table of contents. -->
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

  <UContainer
    v-else
    class="py-10 max-w-3xl space-y-10"
  >
    <header class="space-y-3">
      <h1 class="headline text-3xl sm:text-4xl">
        {{ $t('methodology.title') }}
      </h1>
      <p class="text-lg text-muted">
        {{ $t('methodology.intro') }}
      </p>
    </header>

    <!-- The same rubric grammar the front page teaches: thick bar, the
         section name as an inverted tag. -->
    <section
      v-for="section in sections"
      :key="section.h"
      class="section-bar space-y-4 pt-3"
    >
      <h2 class="section-tag">
        {{ section.h }}
      </h2>
      <p
        v-for="(paragraph, index) in section.p"
        :key="index"
        class="leading-relaxed text-default"
      >
        {{ paragraph }}
      </p>
    </section>

    <section class="space-y-2 border-t border-default pt-6">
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
    </section>
  </UContainer>
</template>
