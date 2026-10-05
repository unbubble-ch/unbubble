<script setup lang="ts">
import { swissDateFormat } from '#shared/domain/locales'
import type { RelatedStory, StoryDetail } from '~/client'

/**
 * The earlier story this one is a new step of, and the later ones that are new
 * steps of it (docs/decisions/0028).
 *
 * On the story page. The front page groups the same stories differently, as
 * one dated row per subject (`SubjectBand`, docs/decisions/0032). A row is a headline and a date and nothing
 * else, the serif headline at reading size and the date at the right edge as
 * everywhere on the site, because it is a pointer to another page and must not
 * read as a second set of articles. The articles stay the page's main call to
 * action, which is why this sits after them. Grey marks a story already
 * opened, as on the front page, and nothing else.
 */
const props = defineProps<{ story: StoryDetail }>()

const { t, locale } = useI18n()
const localePath = useLocalePath()
const { isStorySeen } = useReadMarks()

const dateFormat = computed(() =>
  swissDateFormat(locale.value, { day: 'numeric', month: 'long' })
)
const date = (related: RelatedStory) =>
  related.reported_at ? dateFormat.value.format(new Date(related.reported_at)) : ''

/**
 * Fixed sides, like previous and next: what came before always on the left,
 * what came after always on the right, even when the other side is empty. A
 * lone «Wie es weiterging» used to slide into the left column, where a reader
 * expects the past (owner, 2026-10-05).
 */
const blocks = computed(() =>
  [
    { key: 'before', title: t('story.before'), items: props.story.follows ? [props.story.follows] : [], column: 'md:col-start-1' },
    { key: 'after', title: t('story.after'), items: props.story.followed_by ?? [], column: 'md:col-start-2' }
  ].filter(block => block.items.length)
)
</script>

<template>
  <section
    v-if="blocks.length"
    class="grid gap-8 md:grid-cols-2"
  >
    <div
      v-for="block in blocks"
      :key="block.key"
      class="section-bar pt-3 md:row-start-1"
      :class="block.column"
    >
      <h2 class="section-tag mb-3">
        {{ block.title }}
      </h2>
      <ul class="divide-y divide-default">
        <li
          v-for="related in block.items"
          :key="related.slug"
          class="py-3"
        >
          <NuxtLink
            :to="localePath(`/story/${related.slug}`)"
            class="group flex items-baseline gap-4"
          >
            <span
              class="headline text-read group-hover:underline group-hover:underline-offset-2"
              :class="isStorySeen(related.slug) ? 'text-muted' : 'text-default'"
            >{{ related.title }}</span>
            <span class="ml-auto shrink-0 text-note tabular-nums">{{ date(related) }}</span>
          </NuxtLink>
        </li>
      </ul>
    </div>
  </section>
</template>
