<script setup lang="ts">
import { getStoryQuery } from '~/client/@pinia/colada.gen'

const route = useRoute()
const { t, locale } = useI18n()
const localePath = useLocalePath()
const slug = computed(() => String(route.params.slug))

const { data: story, isLoading, error } = useQuery(
  () => getStoryQuery({ path: { slug: slug.value }, query: { lang: locale.value } })
)

useSeoMeta({
  title: () => story.value?.title ?? t('common.loading'),
  description: () => story.value?.synthesis?.shared_facts ?? t('site.description')
})

const outlets = computed(() => story.value?.outlets ?? [])
const age = computed(() => relativeAge(story.value?.first_published_at, locale.value))

/** Facts about who covered this, in the same order as on the feed tiles. */
const BADGES = ['for_the_left', 'for_the_right', 'contested', 'all_languages', 'public_only']
const badges = computed(() =>
  BADGES.filter(flag => (story.value?.coverage?.flags ?? []).includes(flag))
)

/**
 * Framings and originals live in separate tabs rather than stacked.
 *
 * Both on one page meant a reader met seven framing paragraphs and seven source
 * rows at once, which reads as an article about the news instead of a way into
 * it. The counts sit in the labels so the choice is informed before the click.
 */
const tabs = computed(() => [
  {
    label: t('story.tabPerspectives'),
    slot: 'perspectives' as const,
    badge: story.value?.synthesis?.perspectives?.length ?? 0
  },
  {
    label: t('story.tabSources'),
    slot: 'sources' as const,
    badge: story.value?.sources?.length ?? 0
  }
])
</script>

<template>
  <UContainer class="max-w-6xl py-8">
    <div
      v-if="isLoading"
      class="space-y-4"
    >
      <USkeleton class="h-10 w-3/4" />
      <USkeleton class="h-40 w-full" />
    </div>

    <UAlert
      v-else-if="error"
      color="error"
      variant="subtle"
      :title="$t('common.error')"
    />

    <template v-else-if="story">
      <header class="space-y-4 pb-8">
        <!-- The lead article's own image, same as the feed tile this page was
             opened from -- it was missing here, which made the page look
             unfinished right where a reader arrives. Never a stock photo: an
             outlet that nominated none simply gets the branded fallback. -->
        <PreviewImage
          :src="story.preview_image_url"
          :alt="story.title"
          ratio="wide"
          rounded="rounded-2xl"
          class="max-h-[420px]"
        />

        <div class="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
          <UTooltip :text="$t('story.syndicationHint')">
            <span class="eyebrow underline decoration-dotted">
              {{ $t('story.counts', {
                articles: story.article_count,
                newsrooms: story.newsroom_count
              }) }}
            </span>
          </UTooltip>
          <span
            v-if="age"
            class="text-muted tabular-nums"
          >{{ age }}</span>
        </div>

        <!-- The neutral, generated headline, not any one outlet's. The member
             headlines stay in their own voices further down the page. -->
        <h1 class="headline text-3xl leading-tight sm:text-4xl">
          {{ story.title }}
        </h1>

        <div
          v-if="badges.length"
          class="flex flex-wrap gap-1"
        >
          <UTooltip
            v-for="flag in badges"
            :key="flag"
            :text="$t(`tag.${flag}Hint`)"
          >
            <UBadge
              variant="soft"
              size="sm"
              class="rounded-full"
            >
              {{ $t(`tag.${flag}`) }}
            </UBadge>
          </UTooltip>
        </div>

        <!-- On a narrow screen the sidebar sits below the whole article, so the
             coverage shape is repeated here where it is the first thing seen.
             On desktop the sidebar has it and this would be redundant. -->
        <div class="max-w-sm lg:hidden">
          <CoverageBar :coverage="story.coverage" />
        </div>
      </header>

      <div class="grid gap-8 lg:grid-cols-[minmax(0,1fr)_20rem] lg:gap-10">
        <main class="min-w-0 space-y-8">
          <!-- A story page never depends on the hardest model call succeeding:
               with no approved synthesis in this language the page still
               renders from its member articles (CLAUDE.md 7.3). -->
          <UAlert
            v-if="!story.synthesis"
            color="neutral"
            variant="subtle"
            icon="i-lucide-clock"
            :title="$t('story.synthesisPending')"
            :description="$t('story.synthesisPendingHint')"
          />
          <StoryOverview
            v-else
            :synthesis="story.synthesis"
          />

          <!-- With no synthesis there is nothing to tab between, so the source
               list stands alone rather than sitting behind a single tab. -->
          <SourceList
            v-if="!story.synthesis"
            :sources="story.sources ?? []"
          />
          <UTabs
            v-else
            :items="tabs"
            variant="pill"
            size="lg"
            :ui="{ list: 'bg-[var(--color-pine-50)]', trigger: 'grow font-semibold' }"
            class="gap-5 border-t border-default pt-6"
          >
            <template #perspectives>
              <PerspectiveGroups
                :synthesis="story.synthesis"
                :outlets="outlets"
              />
            </template>
            <template #sources>
              <SourceList
                :sources="story.sources ?? []"
                :standalone="false"
              />
            </template>
          </UTabs>
        </main>

        <aside class="lg:sticky lg:top-6 lg:h-fit">
          <CoverageDetails
            :coverage="story.coverage"
            :outlets="outlets"
          />
        </aside>
      </div>

      <UButton
        variant="link"
        color="neutral"
        :to="localePath('/')"
        icon="i-lucide-arrow-left"
        class="mt-10"
      >
        {{ $t('nav.feed') }}
      </UButton>
    </template>
  </UContainer>
</template>
