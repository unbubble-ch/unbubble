<script setup lang="ts">
import type { StorySummary } from '~/client'

/**
 * One line of the classic list: when, what, who. The time in a fixed column so
 * the headlines align, the tally and the map on the right so the eye can run
 * down either edge.
 */
const props = defineProps<{ story: StorySummary }>()
const localePath = useLocalePath()
const { t, locale } = useI18n()
const renderedAt = useState<number>('rendered-at', () => Date.now())
const age = computed(() => relativeAge(props.story.first_published_at, locale.value, renderedAt.value))
const { isStorySeen } = useReadMarks()
const seen = computed(() => isStorySeen(props.story.slug))
</script>

<template>
  <article class="grid grid-cols-[minmax(0,1fr)] items-center gap-x-8 gap-y-2 py-6 sm:grid-cols-[100px_minmax(0,1fr)_200px]">
    <span class="text-[12px] tabular-nums text-muted">{{ age }}</span>
    <div class="min-w-0">
      <NuxtLink
        :to="localePath(`/story/${story.slug}`)"
        class="group block"
      >
        <h3
          class="headline text-[18px] transition-colors group-hover:text-ink-600"
          :class="seen ? 'text-muted' : ''"
        >
          {{ story.title }}
        </h3>
        <!-- The abstract, two lines: with eight entries instead of twelve,
             the list can afford to say what each story is about. -->
        <p
          v-if="story.summary"
          class="mt-1.5 text-[14px] leading-normal text-muted line-clamp-2"
        >
          {{ story.summary }}
        </p>
      </NuxtLink>
      <p class="mt-1.5 text-[11.5px] text-muted">
        {{ t('story.newsroomCount', { n: talliedNewsrooms(story.outlets) }, talliedNewsrooms(story.outlets)) }}
      </p>
    </div>
    <div class="flex items-center gap-3">
      <LeanDots
        class="min-w-0 flex-1"
        :outlets="story.outlets"
        :flags="story.coverage?.flags"
        size="sm"
      />
      <RegionMap
        :by-language="story.coverage?.by_language"
        :tracked="story.coverage?.newsrooms_tracked"
        :size="40"
        compact
      />
    </div>
  </article>
</template>
