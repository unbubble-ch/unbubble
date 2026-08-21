<script setup lang="ts">
import type { ArticleTeaser } from '~/client'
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

/** Outlets involved, for the perspective blocks and the counts line. */
const outlets = computed(() => story.value?.outlets ?? [])

/** Grouped by language so a reader sees the other regions as regions. */
type Article = ArticleTeaser

const byLanguage = computed<Record<string, Article[]>>(() => {
  const groups: Record<string, Article[]> = {}
  for (const article of story.value?.articles ?? []) {
    const bucket = groups[article.language] ?? (groups[article.language] = [])
    bucket.push(article)
  }
  return groups
})

const LANGUAGE_LABELS: Record<string, string> = {
  de: 'Deutsch',
  fr: 'Français',
  it: 'Italiano'
}
</script>

<template>
  <UContainer class="py-10 max-w-3xl space-y-10">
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
      <header class="space-y-3">
        <h1 class="text-3xl font-bold tracking-tight leading-tight">
          {{ story.title }}
        </h1>

        <!-- Syndication transparency: several mastheads often carry one text,
             so both counts are shown (CLAUDE.md 3.3). -->
        <div class="flex flex-wrap items-center gap-2 text-sm text-muted">
          <UTooltip :text="$t('story.syndicationHint')">
            <span class="underline decoration-dotted">
              {{ $t('story.counts', { articles: story.article_count, newsrooms: story.newsroom_count }) }}
            </span>
          </UTooltip>
          <span aria-hidden="true">·</span>
          <span class="uppercase tracking-wide">
            {{ (story.language_coverage ?? []).join(' / ') }}
          </span>
        </div>

        <div
          v-if="story.topic_tags?.length"
          class="flex flex-wrap gap-1"
        >
          <UBadge
            v-for="tag in story.topic_tags"
            :key="tag"
            variant="soft"
            size="sm"
          >
            {{ tag }}
          </UBadge>
        </div>
      </header>

      <!-- A story page never depends on the hardest model call succeeding: when
           no approved synthesis exists in this language, the page still renders
           from the member articles (CLAUDE.md 7.3). -->
      <UAlert
        v-if="!story.synthesis"
        color="neutral"
        variant="subtle"
        icon="i-lucide-clock"
        :title="$t('story.synthesisPending')"
        :description="$t('story.synthesisPendingHint')"
      />
      <SynthesisView
        v-else
        :synthesis="story.synthesis"
        :outlets="outlets"
      />

      <section class="space-y-4">
        <h2 class="text-xl font-semibold">
          {{ $t('story.sources') }}
        </h2>
        <div
          v-for="(articles, language) in byLanguage"
          :key="language"
          class="space-y-1"
        >
          <h3 class="text-sm font-medium text-muted uppercase tracking-wide">
            {{ LANGUAGE_LABELS[language] ?? language }}
          </h3>
          <ul class="divide-y divide-default">
            <ArticleCard
              v-for="article in articles"
              :key="article.id"
              :article="article"
            />
          </ul>
        </div>
      </section>

      <UButton
        variant="link"
        color="neutral"
        :to="localePath('/')"
        icon="i-lucide-arrow-left"
      >
        {{ $t('nav.feed') }}
      </UButton>
    </template>
  </UContainer>
</template>
