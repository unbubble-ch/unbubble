<script setup lang="ts">
import type { StorySummary } from '~/client'

/**
 * A story that crossed all three language borders, led by the map: this is
 * the one place on the front page where every region is lit, so the map has
 * something to show at 72 px that the letter trio cannot -- how *much* of each
 * region picked it up, as a share of what we track there.
 */
const props = defineProps<{ story: StorySummary }>()
const localePath = useLocalePath()
const { locale } = useI18n()
const age = computed(() => relativeAge(props.story.first_published_at, locale.value))
const { isStorySeen } = useReadMarks()
const seen = computed(() => isStorySeen(props.story.slug))

const counts = computed(() => {
  const by = props.story.coverage?.by_language ?? {}
  const tracked = props.story.coverage?.newsrooms_tracked ?? {}
  return (['de', 'fr', 'it'] as const).map(code => ({ code, n: by[code] ?? 0, of: tracked[code] ?? 0 }))
})
</script>

<template>
  <article class="flex h-full flex-col gap-3">
    <div class="flex items-start justify-between gap-3">
      <RegionMap
        :by-language="story.coverage?.by_language"
        :tracked="story.coverage?.newsrooms_tracked"
        :size="76"
      />
      <dl class="grid grid-cols-[auto_auto] gap-x-2 text-[11px] leading-tight text-muted">
        <template
          v-for="c in counts"
          :key="c.code"
        >
          <dt class="text-right tabular-nums">
            <b class="font-semibold text-default">{{ c.n }}</b>/{{ c.of }}
          </dt>
          <dd class="uppercase">
            {{ c.code }}
          </dd>
        </template>
      </dl>
    </div>
    <p class="flex items-baseline justify-between gap-3 text-[11px] text-muted">
      <span>{{ $t('story.newsroomCount', { n: story.newsroom_count }, story.newsroom_count) }}</span>
      <span
        v-if="age"
        class="tabular-nums"
      >{{ age }}</span>
    </p>
    <NuxtLink
      :to="localePath(`/story/${story.slug}`)"
      class="group block"
    >
      <h3
        class="headline text-[18px] transition-colors group-hover:text-ink-600 line-clamp-3"
        :class="seen ? 'text-muted' : ''"
      >
        {{ story.title }}
      </h3>
    </NuxtLink>
    <LeanDots
      class="mt-auto pt-1"
      :outlets="story.outlets"
      :flags="story.coverage?.flags"
      size="sm"
    />
  </article>
</template>
