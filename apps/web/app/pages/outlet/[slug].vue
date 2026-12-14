<script setup lang="ts">
import type { Locale } from '#shared/domain/locales'
import { formatLean, leanRating } from '#shared/domain/spectrum'
import { qualityRating, scaleMax } from '#shared/domain/quality'
import { getOutletQuery, listOutletsQuery } from '~/client/@pinia/colada.gen'

/**
 * A title's profile, opening on the one question a reader brings here: where
 * does this title stand among all the titles unbubble reads? The Spectrum shows
 * every measured title faint and this one in ink, so the answer is a position
 * among others, not a number on its own -- and the study that measured it is
 * named beneath. This is the page that answers "who are you to call the NZZ
 * right-leaning": we do not, the study does (docs/product.md 1.3, 8.3).
 */
const route = useRoute()
const { t, locale } = useI18n()
const localePath = useLocalePath()

const { data: outlet, isPending, error, refresh } = useQuery(
  () => transportIndependentQuery(
    getOutletQuery({ path: { slug: String(route.params.slug) } })
  )
)
useNotFound(error, refresh, 'Outlet not found')
const { data: all } = useQuery(() => transportIndependentQuery(listOutletsQuery()))

/**
 * The title's own description in the reader's language where the seeds carry
 * one, else a sentence of facts the page shows anyway: region and owner. Never
 * the lean or the quality score: in a meta tag the study's name would not
 * travel with the number, and a bare position would read as unbubble's.
 */
usePageHead({ data: outlet, error, refresh }, (value) => {
  const own = clampDescription(markdownToPlain(value.description_md?.[locale.value as Locale]))
  const region = t(`coverage.region_${value.language}`)
  const description = own ?? t('outlet.metaDescription', { name: value.name, region, owner: value.newsroom.owner.name })
  return {
    seo: { title: value.name, description, ogTitle: value.name, ogDescription: description }
  }
})

/** The Wikipedia lead in the reader's language, falling back to any we have. */
const summary = computed(() => {
  const value = outlet.value?.summary as Record<string, { text: string, title: string, url: string }> | undefined
  if (!value) return null
  return value[locale.value] ?? value.de ?? value.fr ?? value.it ?? null
})

const description = computed(() => {
  const value = outlet.value?.description_md
  return value ? value[locale.value as Locale] : null
})

const lean = computed(() => (outlet.value ? leanRating(outlet.value) : undefined))
const quality = computed(() => qualityRating(outlet.value?.ratings))

/** The other tracked titles, drawn faint behind this one. */
const others = computed(() => (all.value ?? []).filter(o => o.newsroom.id !== outlet.value?.newsroom.id))
const trackedCount = computed(() => new Set((all.value ?? []).map(o => o.newsroom.id)).size)

const qualityLabel = computed(() => {
  const rating = quality.value
  if (!rating || rating.value == null) return null
  const max = scaleMax(rating)
  return `${max === 100 ? String(Math.round(rating.value)) : rating.value.toFixed(1).replace('.', ',')} / ${max}`
})
</script>

<template>
  <div class="py-8">
    <USkeleton
      v-if="isPending"
      class="h-40 w-full"
    />
    <UAlert
      v-else-if="error"
      color="error"
      variant="subtle"
      :title="$t('common.error')"
    />

    <template v-else-if="outlet">
      <div class="grid gap-10 lg:grid-cols-2 lg:gap-16">
        <!-- Who this is. -->
        <header class="space-y-4">
          <p class="eyebrow">
            {{ $t('outlet.medium') }} · {{ $t(`coverage.region_${outlet.language}`) }} · {{ $t(`outlet.cadence_${outlet.cadence}`) }}<template v-if="outlet.paywall_model !== 'free'">
              · {{ $t(`outlet.paywall_${outlet.paywall_model}`) }}
            </template>
          </p>
          <div class="flex items-center gap-3">
            <OutletFavicon
              :src="outlet.favicon_url"
              :name="outlet.name"
              :size="34"
            />
            <h1 class="headline text-3xl sm:text-4xl">
              {{ outlet.name }}
            </h1>
          </div>
          <p class="text-note leading-relaxed text-muted">
            <span v-if="outlet.founded_year">{{ $t('outlet.founded', { year: outlet.founded_year }) }} · </span>
            <span v-if="outlet.newsroom.city || outlet.headquarters">{{ outlet.newsroom.city ?? outlet.headquarters }} · </span>
            <span v-if="outlet.newsroom.editor_in_chief">{{ $t('outlet.editorInChief') }} <b class="font-semibold text-default">{{ outlet.newsroom.editor_in_chief }}</b> · </span>
            <b class="font-semibold text-default">{{ outlet.newsroom.name }}</b>
            <template v-if="outlet.publisher">
              →
              <ULink
                :to="localePath(`/publisher/${outlet.publisher.slug}`)"
                class="font-semibold text-default underline decoration-hairline underline-offset-2 hover:decoration-current"
              >{{ outlet.publisher.name }}</ULink>
              <span v-if="outlet.publisher.ownership_type"> ({{ $t(`ownership.${outlet.publisher.ownership_type}`) }})</span>
            </template>
          </p>
          <p
            v-if="description"
            class="prose-serif text-lede text-default"
          >
            {{ description }}
          </p>
          <!-- The encyclopaedia's words, visibly not ours; the link is the
               attribution CC BY-SA requires. -->
          <p
            v-if="summary"
            class="text-read leading-relaxed text-default"
          >
            {{ summary.text }}
            <span class="text-muted">
              <a
                :href="summary.url"
                target="_blank"
                rel="noopener"
                class="underline decoration-hairline underline-offset-2 hover:decoration-current"
              >Wikipedia</a>, CC BY-SA
            </span>
          </p>
        </header>

        <!-- Where it stands, among all the others. -->
        <section class="space-y-8">
          <div>
            <p class="eyebrow">
              {{ $t('outlet.positionAmong', { n: trackedCount }) }}
            </p>
            <div class="mt-6 pb-4">
              <LeanSpectrum
                :outlets="[outlet]"
                :ghosts="others"
                :highlight="outlet.newsroom.id"
                size="lg"
                labels
              />
            </div>
            <p class="mt-3 text-meta leading-relaxed text-muted">
              <template v-if="lean && lean.value != null">
                <b class="font-semibold text-default tabular-nums">{{ formatLean(lean.value) }}</b> ·
                {{ $t('outlet.accordingTo', { study: lean.citation.study, year: lean.citation.year }) }} ·
                {{ $t('outlet.measuredTitle', { title: lean.citation.measured_title }) }}.
                {{ $t('outlet.cutNote', { cut: outlet.lean_right_min }) }}
              </template>
              <template v-else-if="lean && lean.side">
                <b class="font-semibold text-default">{{ $t(`coverage.${lean.side}`) }}</b> · {{ $t('outlet.ownJudgement') }} {{ $t('outlet.noPositionOnScale') }}
              </template>
              <template v-else>
                {{ $t('outlet.noRatingHint') }}
              </template>
              {{ $t('outlet.ghostsNote') }}
            </p>
          </div>

          <div>
            <p class="eyebrow flex justify-between gap-4">
              <span>{{ $t('dimension.quality') }}</span>
              <span
                v-if="quality"
                class="font-medium normal-case tracking-normal"
              >{{ quality.citation.study }} ({{ quality.citation.year }})</span>
            </p>
            <div class="mt-3">
              <QualityDashboard
                v-if="outlet.quality_detail"
                :detail="outlet.quality_detail"
              />
              <p
                v-else-if="qualityLabel && quality"
                class="text-sm"
              >
                <b class="font-semibold tabular-nums">{{ qualityLabel }}</b>
                <span class="text-muted"> · {{ $t('outlet.measuredTitle', { title: quality.citation.measured_title }) }}</span>
              </p>
              <p
                v-else
                class="text-sm text-muted"
              >
                {{ $t('outlet.noQualityHint') }}
              </p>
            </div>
          </div>
        </section>
      </div>

      <!-- Who owns it, as a chain and a bar. The masthead / newsroom / house
           distinction is the one the story gate counts on. -->
      <section
        v-if="outlet.publisher"
        class="section-rule mt-12 grid gap-8 pt-5 lg:grid-cols-2 lg:gap-16"
      >
        <div>
          <p class="eyebrow">
            {{ $t('outlet.whoIsBehind') }}
          </p>
          <ol class="mt-3 space-y-1.5 text-sm">
            <li class="flex items-center gap-2">
              <OutletFavicon
                :src="outlet.favicon_url"
                :name="outlet.name"
              />
              <span class="font-semibold">{{ outlet.name }}</span>
              <span class="text-xs text-muted">{{ $t('outlet.theTitle') }}</span>
            </li>
            <li class="flex items-center gap-2 pl-3">
              <span class="text-muted">↳</span>
              <span class="font-semibold">{{ outlet.newsroom.name }}</span>
              <span
                v-if="outlet.newsroom.editor_in_chief"
                class="text-xs text-muted"
              >{{ outlet.newsroom.editor_in_chief }}</span>
            </li>
            <li class="flex flex-wrap items-center gap-2 pl-6">
              <span class="text-muted">↳</span>
              <ULink
                :to="localePath(`/publisher/${outlet.publisher.slug}`)"
                class="font-semibold hover:underline"
              >{{ outlet.publisher.name }}</ULink>
              <span
                v-if="outlet.publisher.ownership_type"
                class="text-xs text-muted"
              >{{ $t(`ownership.${outlet.publisher.ownership_type}`) }}</span>
            </li>
          </ol>
          <ULink
            :to="localePath(`/publisher/${outlet.publisher.slug}`)"
            class="mt-3 inline-block text-xs text-muted underline decoration-hairline underline-offset-2 hover:text-default"
          >{{ $t('outlet.moreOnPublisher', { name: outlet.publisher.name }) }}</ULink>
        </div>
        <div v-if="outlet.publisher.shareholders?.length">
          <p class="eyebrow">
            {{ $t('ownership.controlledBy') }}
          </p>
          <div class="mt-3">
            <OwnershipBar :holders="outlet.publisher.shareholders" />
          </div>
        </div>
      </section>

      <section class="section-rule mt-12 flex flex-wrap items-center gap-6 pt-5">
        <RegionMap
          :by-language="{ [outlet.language]: 1 }"
          :tracked="{ [outlet.language]: 1 }"
          :size="120"
        />
        <div>
          <p class="eyebrow">
            {{ $t('outlet.languageRegion') }}
          </p>
          <p class="mt-1 text-sm">
            {{ $t(`coverage.region_${outlet.language}`) }}
          </p>
        </div>
      </section>

      <OutletReaderStats
        :slug="outlet.slug"
        :name="outlet.name"
      />
    </template>
  </div>
</template>
