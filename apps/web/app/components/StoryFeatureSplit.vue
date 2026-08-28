<script setup lang="ts">
import type { StorySummary } from '~/client'

/**
 * The broad-coverage block, laid out the way a newspaper lays out its second
 * page: one story large with its picture, the next three as text beside it,
 * separated by hairlines. A second row mirrors the first -- the alternation is
 * what keeps a long page from reading as a grid of equal boxes.
 *
 * Whatever the API sent beyond the two rows is not hidden behind a count: it
 * follows as a compact two-column headline list, so the block shows everything
 * it was given and nothing on the page says "and N more" without a way to see
 * them.
 */
const props = defineProps<{ stories: StorySummary[] }>()

interface Row { lead: StorySummary, side: StorySummary[], reverse: boolean }

const rows = computed<Row[]>(() => {
  const out: Row[] = []
  const list = props.stories
  let i = 0
  let reverse = false
  while (i < list.length && out.length < 2) {
    const lead = list[i]!
    const side = list.slice(i + 1, i + 4)
    out.push({ lead, side, reverse })
    i += 1 + side.length
    reverse = !reverse
  }
  return out
})

const rest = computed(() => {
  const shown = rows.value.reduce((n, row) => n + 1 + row.side.length, 0)
  return props.stories.slice(shown)
})
const restHalves = computed(() => {
  const half = Math.ceil(rest.value.length / 2)
  return [rest.value.slice(0, half), rest.value.slice(half)].filter(h => h.length)
})
</script>

<template>
  <div class="divide-y divide-default">
    <div
      v-for="(row, index) in rows"
      :key="index"
      class="grid gap-8 py-6 first:pt-0 md:grid-cols-12 md:gap-10"
    >
      <div
        class="md:col-span-7"
        :class="row.reverse ? 'md:order-2' : ''"
      >
        <!-- A lead without a publisher-nominated picture is a text lead, not
             a lead with a placeholder where the picture would be. -->
        <StoryTile
          :story="row.lead"
          variant="card"
          size="lg"
          :image="Boolean(row.lead.preview_image_url)"
        />
      </div>
      <div
        v-if="row.side.length"
        class="divide-y divide-default md:col-span-5"
        :class="row.reverse ? 'md:order-1 md:border-r md:border-default md:pr-10' : 'md:border-l md:border-default md:pl-10'"
      >
        <StoryTile
          v-for="story in row.side"
          :key="story.id"
          :story="story"
          variant="row"
          class="py-4 first:pt-0 last:pb-0"
        />
      </div>
    </div>

    <!-- The rest, compact. -->
    <div
      v-if="rest.length"
      class="grid gap-x-10 py-6 md:grid-cols-2"
    >
      <div
        v-for="(half, index) in restHalves"
        :key="index"
        class="divide-y divide-default"
        :class="index ? 'md:border-l md:border-default md:pl-10 md:-ml-5' : ''"
      >
        <StoryTile
          v-for="story in half"
          :key="story.id"
          :story="story"
          variant="row"
          size="compact"
          class="py-3 first:pt-0 last:pb-0"
        />
      </div>
    </div>
  </div>
</template>
