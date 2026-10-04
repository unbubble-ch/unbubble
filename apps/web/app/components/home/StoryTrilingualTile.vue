<script setup lang="ts">
import type { ResolvedCard } from '#shared/domain/story'

/**
 * A story that crossed all three language borders. The section head already
 * makes that claim for every story in the block, so the tile carries nothing
 * above the title -- no map, no per-region counts, no kicker; each was a
 * second heading in miniature (owner, 2026-09-02). The headline leads, and
 * the one instrument kept is the page's ordinary horizontal
 * links · Mitte · rechts tally. The «Einordnungen» count is not a heading but
 * the same signal every other card carries, so it follows the summary on a
 * line of its own.
 */
const props = defineProps<{ story: ResolvedCard }>()
const localePath = useLocalePath()
const { isStorySeen } = useReadMarks()
const seen = computed(() => isStorySeen(props.story.slug))
</script>

<template>
  <article class="flex h-full flex-col gap-3">
    <NuxtLink
      :to="localePath(`/story/${story.slug}`)"
      class="group block"
    >
      <h3
        class="headline text-lede transition-colors group-hover:text-ink-600 line-clamp-3"
        :class="seen ? 'text-muted' : ''"
      >
        {{ story.title }}
      </h3>
      <p
        v-if="story.summary"
        class="mt-2 text-note leading-normal text-muted line-clamp-3"
      >
        {{ story.summary }}
      </p>
    </NuxtLink>
    <p
      v-if="story.commentary_count"
      class="-mt-1 text-note text-muted"
    >
      <CommentaryCount
        :story="story"
        standalone
      />
    </p>
    <LeanDots
      class="mt-auto pt-2"
      :outlets="story.outlets"
      :flags="story.coverage?.flags"
      size="sm"
    />
  </article>
</template>
