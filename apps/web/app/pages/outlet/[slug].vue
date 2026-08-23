<script setup lang="ts">
import { getOutletQuery } from '~/client/@pinia/colada.gen'

const route = useRoute()
const { t } = useI18n()
const { locale } = useI18n()
const localePath = useLocalePath()

const { data: outlet, isLoading, error } = useQuery(
  () => getOutletQuery({ path: { slug: String(route.params.slug) } })
)

useSeoMeta({ title: () => outlet.value?.name ?? t('common.loading') })

const description = computed(() => {
  const value = outlet.value?.description_md
  if (!value) return null
  return value[locale.value as 'de' | 'fr' | 'it']
})
</script>

<template>
  <UContainer class="py-10 max-w-3xl space-y-8">
    <USkeleton
      v-if="isLoading"
      class="h-40 w-full"
    />
    <UAlert
      v-else-if="error"
      color="error"
      variant="subtle"
      :title="$t('common.error')"
    />

    <template v-else-if="outlet">
      <header class="space-y-3">
        <div class="flex items-center gap-3">
          <OutletFavicon
            :src="outlet.favicon_url"
            :name="outlet.name"
            :size="40"
          />
          <h1 class="text-3xl font-bold tracking-tight">
            {{ outlet.name }}
          </h1>
        </div>
        <!-- Founded and where the desk sits. Neither is in a register or an
             Impressum, so both come from Wikidata, which is what that source is
             for here: filling a gap, never overwriting a sourced value. -->
        <p class="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted">
          <span v-if="outlet.founded_year">{{ $t('outlet.founded', { year: outlet.founded_year }) }}</span>
          <span v-if="outlet.newsroom.city || outlet.headquarters">
            {{ outlet.newsroom.city ?? outlet.headquarters }}
          </span>
          <span class="uppercase">{{ outlet.language }}</span>
          <span v-if="outlet.paywall_model !== 'free'">{{ $t(`outlet.paywall_${outlet.paywall_model}`) }}</span>
        </p>
        <p
          v-if="description"
          class="text-default"
        >
          {{ description }}
        </p>
      </header>

      <!-- The chain, rendered as a chain: masthead, then the desk that writes
           it, then the house that owns the desk. This is the distinction the
           story gate counts on -- seven Tamedia titles carrying one text are one
           newsroom -- and stating it here is what lets "7 Artikel, 3 Redaktionen"
           mean something to a reader who followed the link. -->
      <section
        v-if="outlet.publisher"
        class="space-y-3 rounded-xl border border-default p-4"
      >
        <p class="eyebrow">
          {{ $t('outlet.whoIsBehind') }}
        </p>
        <ol class="space-y-2 text-sm">
          <li class="flex items-center gap-2">
            <OutletFavicon
              :src="outlet.favicon_url"
              :name="outlet.name"
            />
            <span class="font-medium">{{ outlet.name }}</span>
            <span class="text-xs text-muted">{{ $t('outlet.theTitle') }}</span>
          </li>
          <li class="flex items-center gap-2 pl-3">
            <span class="text-muted">↳</span>
            <span class="font-medium">{{ outlet.newsroom.name }}</span>
            <span
              v-if="outlet.newsroom.editor_in_chief"
              class="text-xs text-muted"
            >{{ outlet.newsroom.editor_in_chief }}</span>
          </li>
          <li class="flex flex-wrap items-center gap-2 pl-6">
            <span class="text-muted">↳</span>
            <ULink
              :to="localePath(`/publisher/${outlet.publisher.slug}`)"
              class="font-medium hover:underline"
            >{{ outlet.publisher.name }}</ULink>
            <UBadge
              v-if="outlet.publisher.ownership_type"
              color="primary"
              variant="subtle"
              size="sm"
            >
              {{ $t(`ownership.${outlet.publisher.ownership_type}`) }}
            </UBadge>
          </li>
        </ol>
        <!-- The share split, on the page about the title rather than one click
             away: who can lean on this newsroom is part of reading it. -->
        <OwnershipBar
          v-if="outlet.publisher.shareholders?.length"
          :holders="outlet.publisher.shareholders"
        />
        <ULink
          :to="localePath(`/publisher/${outlet.publisher.slug}`)"
          class="inline-block text-xs text-muted underline hover:text-default"
        >{{ $t('outlet.moreOnPublisher', { name: outlet.publisher.name }) }}</ULink>
      </section>

      <section class="space-y-3">
        <h2 class="text-xl font-semibold">
          {{ $t('outlet.ratings') }}
        </h2>
        <!-- This section is the answer to "who are you to call NZZ
             right-leaning". We do not: the study does, and it is named here. -->
        <template v-if="outlet.ratings?.length">
          <div
            v-for="rating in outlet.ratings"
            :key="rating.dimension"
            class="space-y-1"
          >
            <div class="flex items-center gap-2">
              <!-- The dimension named in the reader's language, not as the
                   database key. "left_right" and "quality" were being printed
                   raw. -->
              <span class="text-sm font-medium">{{ $t(`dimension.${rating.dimension}`) }}</span>
              <!-- Each scale rendered as what it is. A left-right score is
                   signed and belongs on a badge; a 0-100 quality score is not,
                   and "+50" implied a direction the study never measured. -->
              <QualityStars
                v-if="rating.dimension === 'quality'"
                :rating="rating"
              />
              <LeanBadge
                v-else
                :rating="rating"
              />
            </div>
            <p class="text-xs text-muted">
              {{ rating.citation.study }} ({{ rating.citation.year }}) ·
              {{ $t('outlet.measuredTitle', { title: rating.citation.measured_title }) }}
            </p>
          </div>
        </template>
        <div
          v-else
          class="space-y-1"
        >
          <LeanBadge :rating="null" />
          <p class="text-xs text-muted">
            {{ $t('outlet.noRatingHint') }}
          </p>
        </div>
      </section>
    </template>
  </UContainer>
</template>
