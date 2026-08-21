<script setup lang="ts">
import { homeQuery } from '~/client/@pinia/colada.gen'

/**
 * The front page. Structured like a newspaper, but ranked by *coverage* rather
 * than by editorial judgement — every section answers a factual question the
 * data can settle.
 *
 * The sections that rest on fög ratings say how many newsrooms they rest on.
 * Language region and public-versus-private are complete for every outlet;
 * left-right is not, because fög measured no Italian-language title.
 */
const { t, locale } = useI18n()
const localePath = useLocalePath()

const { data, isLoading, error, refresh } = useQuery(
  () => homeQuery({ query: { lang: locale.value, per_section: 4 } })
)

useSeoMeta({
  title: () => t('feed.title'),
  description: () => t('site.description')
})

const regionSections = computed(() => [
  { code: 'de', title: t('home.regionDe') },
  { code: 'fr', title: t('home.regionFr') },
  { code: 'it', title: t('home.regionIt') }
])
</script>

<template>
  <div>
    <UContainer class="py-8 space-y-14">
      <UAlert
        v-if="error"
        color="error"
        variant="subtle"
        :title="$t('common.error')"
        :actions="[{ label: $t('common.retry'), onClick: () => refresh() }]"
      />

      <div
        v-else-if="isLoading"
        class="space-y-8"
      >
        <USkeleton class="h-56 w-full" />
        <div class="grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
          <USkeleton
            v-for="n in 4"
            :key="n"
            class="h-28 w-full"
          />
        </div>
      </div>

      <template v-else-if="data">
        <!-- Hero: the most-covered story of the day. The dark panel is the
             reference design's hero treatment; where it carried a photograph,
             this carries the coverage breakdown. -->
        <section
          v-if="data.lead"
          class="rounded-2xl bg-primary-950 text-white p-8 md:p-12"
        >
          <p class="text-xs uppercase tracking-widest text-white/60 mb-3">
            {{ $t('home.lead') }}
          </p>
          <NuxtLink
            :to="localePath(`/story/${data.lead.slug}`)"
            class="block group"
          >
            <h1 class="text-3xl md:text-5xl font-bold leading-tight tracking-tight max-w-3xl group-hover:underline decoration-2 underline-offset-4">
              {{ data.lead.title }}
            </h1>
          </NuxtLink>
          <div class="mt-6 max-w-md">
            <CoverageBar :coverage="data.lead.coverage" />
          </div>
          <UButton
            :to="localePath(`/story/${data.lead.slug}`)"
            class="mt-6"
            color="neutral"
            variant="solid"
            trailing-icon="i-lucide-arrow-right"
          >
            {{ $t('story.perspectives') }}
          </UButton>
        </section>

        <HomeSection
          :title="$t('home.breaking')"
          :stories="data.breaking ?? []"
        />

        <!-- The two blind-spot sections. Each states the number of rated
             newsrooms behind it, because "the left is not covering this" is a
             claim and must show its basis. -->
        <HomeSection
          :title="$t('home.forTheLeft')"
          :hint="$t('home.forTheLeftHint')"
          :stories="data.for_the_left?.stories ?? []"
          :rated-newsrooms="data.for_the_left?.rated_newsrooms"
        />

        <div class="grid gap-10 lg:grid-cols-2">
          <HomeSection
            :title="$t('home.mostContested')"
            :hint="$t('home.mostContestedHint')"
            :stories="data.most_contested?.stories ?? []"
            :rated-newsrooms="data.most_contested?.rated_newsrooms"
            layout="list"
          />
          <HomeSection
            :title="$t('home.latest')"
            :stories="data.latest ?? []"
            layout="list"
          />
        </div>

        <HomeSection
          :title="$t('home.forTheRight')"
          :hint="$t('home.forTheRightHint')"
          :stories="data.for_the_right?.stories ?? []"
          :rated-newsrooms="data.for_the_right?.rated_newsrooms"
        />

        <!-- Cross-language reach: the signal only perspekt has. -->
        <HomeSection
          :title="$t('home.allThree')"
          :hint="$t('home.allThreeHint')"
          :stories="data.all_three_languages ?? []"
        />

        <div class="grid gap-10 lg:grid-cols-3">
          <HomeSection
            v-for="region in regionSections"
            :key="region.code"
            :title="region.title"
            :stories="data.by_region?.[region.code] ?? []"
            layout="list"
          />
        </div>

        <HomeSection
          :title="$t('home.publicOnly')"
          :hint="$t('home.publicOnlyHint')"
          :stories="data.public_only?.stories ?? []"
        />
      </template>
    </UContainer>
  </div>
</template>
