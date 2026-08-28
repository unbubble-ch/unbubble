<script setup lang="ts">
import type { StorySummary } from '~/client'

/**
 * A vertical list of stories, paginated.
 *
 * Pagination rather than a carousel because a vertical row is read down rather
 * than scanned across, and an infinite column pushes everything below it off the
 * page. Client-side over data already in the payload, so paging is instant and
 * every story stays in the HTML a crawler receives.
 */
const props = defineProps<{ stories: StorySummary[], perPage?: number, featureFirst?: boolean }>()

const size = computed(() => props.perPage ?? 6)
const page = ref(1)
const pages = computed(() => Math.max(1, Math.ceil(props.stories.length / size.value)))

const visible = computed(() =>
  props.stories.slice((page.value - 1) * size.value, page.value * size.value)
)

// Back to page one when the list changes underneath us. Staying on page three of
// a list that now has one page shows an empty column.
watch(() => props.stories.map(s => s.id).join(), () => {
  page.value = 1
})
</script>

<template>
  <div class="space-y-4">
    <div class="divide-y divide-default">
      <StoryTile
        v-for="(story, index) in visible"
        :key="story.id"
        :story="story"
        variant="row"
        :size="featureFirst && index === 0 && page === 1 ? 'lg' : 'md'"
        class="py-3.5 first:pt-0"
      />
    </div>
    <div
      v-if="pages > 1"
      class="flex items-center justify-between gap-4 text-xs text-muted"
    >
      <UButton
        :disabled="page === 1"
        color="neutral"
        variant="ghost"
        size="xs"
        icon="i-lucide-chevron-left"
        :aria-label="$t('home.scrollBack')"
        @click="page = Math.max(1, page - 1)"
      />
      <span class="tabular-nums">{{ page }} / {{ pages }}</span>
      <UButton
        :disabled="page === pages"
        color="neutral"
        variant="ghost"
        size="xs"
        icon="i-lucide-chevron-right"
        :aria-label="$t('home.scrollForward')"
        @click="page = Math.min(pages, page + 1)"
      />
    </div>
  </div>
</template>
