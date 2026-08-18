<script setup lang="ts">
import { getStoryQuery } from '~/client/@pinia/colada.gen'

const route = useRoute()
const { t, locale } = useI18n()
const slug = computed(() => String(route.params.slug))

const { data: story, isLoading, error } = useQuery(
  () => getStoryQuery({ path: { slug: slug.value }, query: { lang: locale.value } })
)

useSeoMeta({ title: () => story.value?.title ?? t('common.loading') })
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
        <h1 class="text-3xl font-bold tracking-tight">
          {{ story.title }}
        </h1>
        <UTooltip :text="$t('story.syndicationHint')">
          <p class="text-sm text-muted">
            {{ $t('story.counts', { articles: story.article_count, newsrooms: story.newsroom_count }) }}
          </p>
        </UTooltip>
      </header>

      <!-- A story page never depends on the hardest LLM call succeeding. If
           the synthesis failed validation twice, the page still renders from
           the member articles (CLAUDE.md 7.3). -->
      <UAlert
        v-if="!story.synthesis"
        color="neutral"
        variant="subtle"
        :title="$t('story.synthesisPending')"
        :description="$t('story.synthesisPendingHint')"
      />

      <section
        v-else
        class="space-y-6"
      >
        <!-- Rendered as text, not HTML. Phase 4 swaps this for a markdown
             renderer with sanitisation: the string is model output, so it is
             never trusted as markup. -->
        <div class="prose dark:prose-invert max-w-none whitespace-pre-line">
          {{ story.synthesis.output_md }}
        </div>
        <p class="text-xs text-muted border-l-2 border-default pl-3">
          {{ $t('story.noVerdict') }}
        </p>
      </section>

      <section class="space-y-4">
        <h2 class="text-xl font-semibold">
          {{ $t('story.sources') }}
        </h2>
        <ul class="space-y-4">
          <li
            v-for="article in story.articles"
            :key="article.id"
            class="space-y-1"
          >
            <OutletChip :outlet="article.outlet" />
            <!-- Headlines stay in their original language on purpose: seeing
                 the actual French headline is the bubble-breaking part. -->
            <p class="font-medium leading-snug">
              {{ article.title }}
            </p>
            <p
              v-if="article.gist"
              class="text-sm text-muted"
            >
              {{ article.gist }}
            </p>
            <!-- Reading the original is the conversion metric, not time on
                 perspekt. So this is the primary action on the page. -->
            <UButton
              :to="article.url"
              target="_blank"
              rel="noopener"
              trailing-icon="i-lucide-external-link"
              size="sm"
            >
              {{ $t('story.readOriginal') }}
            </UButton>
          </li>
        </ul>
      </section>
    </template>
  </UContainer>
</template>
