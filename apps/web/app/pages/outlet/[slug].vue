<script setup lang="ts">
import { getOutletQuery } from '~/client/@pinia/colada.gen'

const route = useRoute()
const { t } = useI18n()
const { locale } = useI18n()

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
      <header class="space-y-2">
        <h1 class="text-3xl font-bold tracking-tight">
          {{ outlet.name }}
        </h1>
        <p
          v-if="description"
          class="text-muted"
        >
          {{ description }}
        </p>
      </header>

      <dl class="grid gap-3 sm:grid-cols-2 text-sm">
        <div>
          <dt class="text-muted">
            {{ $t('outlet.newsroom') }}
          </dt>
          <dd>{{ outlet.newsroom.name }}</dd>
        </div>
        <div>
          <dt class="text-muted">
            {{ $t('outlet.owner') }}
          </dt>
          <dd>{{ outlet.newsroom.owner.name }}</dd>
        </div>
        <div>
          <dt class="text-muted">
            {{ $t('outlet.language') }}
          </dt>
          <dd class="uppercase">
            {{ outlet.language }}
          </dd>
        </div>
      </dl>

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
              <span class="text-sm font-medium">{{ rating.dimension }}</span>
              <LeanBadge :rating="rating" />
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
