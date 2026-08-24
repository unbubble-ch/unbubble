<script setup lang="ts">
import type { StorySummary } from '~/client'

defineProps<{ story: StorySummary }>()
const localePath = useLocalePath()
</script>

<template>
  <UCard :ui="{ body: 'space-y-3' }">
    <ULink
      :to="localePath(`/story/${story.slug}`)"
      class="block"
    >
      <h2 class="text-lg font-semibold leading-snug hover:text-primary">
        {{ story.title }}
      </h2>
    </ULink>

    <div class="flex flex-wrap items-center gap-2 text-sm text-muted">
      <!-- Syndication transparency: several mastheads often carry one text. -->
      <UTooltip :text="$t('story.syndicationHint')">
        <span>
          {{ $t('story.counts', {
            articles: $t('story.articleCount', { n: story.article_count }, story.article_count),
            newsrooms: $t('story.newsroomCount', { n: story.newsroom_count }, story.newsroom_count)
          }) }}
        </span>
      </UTooltip>
      <span aria-hidden="true">·</span>
      <span class="uppercase tracking-wide">{{ (story.language_coverage ?? []).join(' / ') }}</span>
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
  </UCard>
</template>
