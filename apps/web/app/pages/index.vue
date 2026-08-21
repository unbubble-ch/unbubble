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
        <!-- Hero, matching the template's split panel: deep green text side,
             image side. Ours also carries the coverage bar, which is the thing
             a newspaper front page cannot show. -->
        <section
          v-if="data.lead"
          class="grid md:grid-cols-2 rounded-2xl overflow-hidden bg-pine-900 text-white"
        >
          <div class="p-7 sm:p-10 flex flex-col justify-center gap-5 order-2 md:order-1">
            <p class="eyebrow text-white/50">
              {{ $t('home.lead') }}
            </p>
            <NuxtLink
              :to="localePath(`/story/${data.lead.slug}`)"
              class="group"
            >
              <h1 class="headline text-2xl sm:text-3xl lg:text-4xl group-hover:underline decoration-2 underline-offset-4">
                {{ data.lead.title }}
              </h1>
            </NuxtLink>
            <p class="text-sm text-white/70">
              {{ $t('story.counts', { articles: data.lead.article_count, newsrooms: data.lead.newsroom_count }) }}
            </p>
            <div class="max-w-sm [&_p]:text-white/60">
              <CoverageBar :coverage="data.lead.coverage" />
            </div>
            <UButton
              :to="localePath(`/story/${data.lead.slug}`)"
              class="self-start rounded-full"
              color="neutral"
              variant="solid"
              trailing-icon="i-lucide-arrow-right"
            >
              {{ $t('story.perspectives') }}
            </UButton>
          </div>

          <NuxtLink
            :to="localePath(`/story/${data.lead.slug}`)"
            class="order-1 md:order-2 min-h-56 md:min-h-0"
          >
            <PreviewImage
              :src="data.lead.preview_image_url"
              :alt="data.lead.title"
              rounded="rounded-none"
              class="h-full !aspect-auto"
            />
          </NuxtLink>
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

        <!-- Cross-language reach: the signal only unbubble has. -->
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
