<script setup lang="ts">
import type { ArticleTeaser } from '~/client'

defineProps<{ article: ArticleTeaser }>()
</script>

<template>
  <li class="py-4 space-y-2">
    <div class="flex flex-wrap items-center gap-2">
      <OutletChip :outlet="article.outlet" />
      <UBadge
        v-if="article.is_opinion"
        color="neutral"
        variant="outline"
        size="sm"
      >
        {{ $t('story.opinion') }}
      </UBadge>
    </div>

    <!-- The original headline, deliberately untranslated: seeing the actual
         French or Italian headline is part of the bubble-breaking experience
         (CLAUDE.md 8.2). -->
    <p
      class="font-medium leading-snug"
      :lang="article.language"
    >
      {{ article.title }}
    </p>

    <!-- ...with a one-line gist underneath in the reader's own language. -->
    <p
      v-if="article.gist"
      class="text-sm text-muted"
    >
      {{ article.gist }}
    </p>

    <!-- Reading the original is the conversion metric, not time on unbubble,
         so this is the primary action (CLAUDE.md 8.2). -->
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
</template>
