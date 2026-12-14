<script setup lang="ts">
import type { ResolvedCard } from '#shared/domain/story'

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
const props = defineProps<{
  stories: ResolvedCard[]
  /**
   * Show the lead's publisher image. Off for sections outside the image
   * budget (design decision 2026-08-28: pictures only on the lead and the
   * broad-coverage block) -- the split's rhythm works as pure text too.
   */
  image?: boolean
}>()

interface Row { lead: ResolvedCard, side: ResolvedCard[], reverse: boolean }

const rows = computed<Row[]>(() => {
  const out: Row[] = []
  const list = props.stories
  let i = 0
  let reverse = false
  // Two side stories per row, not three: with the six the section holds, two
  // rows of 1+2 mirror each other exactly, while 1+3 followed by 1+1 leaves
  // the second side column looking like two stories fell out of it (owner's
  // rule: no layout may show a slot the data did not fill).
  while (i < list.length && out.length < 2) {
    const lead = list[i]!
    const side = list.slice(i + 1, i + 3)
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
      class="grid gap-10 py-10 first:pt-0 md:grid-cols-12 md:gap-12"
    >
      <div
        :class="[row.side.length ? 'md:col-span-7' : 'md:col-span-12', row.reverse ? 'md:order-2' : '']"
      >
        <!-- A lead without a publisher-nominated picture is a text lead, not
             a lead with a placeholder where the picture would be. -->
        <StoryTile
          :story="row.lead"
          variant="card"
          size="lg"
          :image="image !== false && Boolean(row.lead.illustration_url)"
        />
      </div>
      <!-- Each side story takes an equal share of the lead's height and
           centres its content in that share, so slack spreads evenly around
           every entry instead of pooling above and below the column. The
           abstract's line budget scales with the share: the text runs until
           the space stops it, not a clamp sized for a denser list. -->
      <div
        v-if="row.side.length"
        class="divide-y divide-default md:col-span-5 md:flex md:flex-col"
        :class="row.reverse ? 'md:order-1 md:border-r md:border-default md:pr-12' : 'md:border-l md:border-default md:pl-12'"
      >
        <StoryTile
          v-for="story in row.side"
          :key="story.id"
          :story="story"
          variant="row"
          stacked
          :summary-lines="row.side.length > 1 ? 4 : 6"
          class="py-7 first:pt-0 last:pb-0 md:flex md:flex-1 md:flex-col md:justify-center"
        />
      </div>
    </div>

    <!-- The rest, compact. -->
    <div
      v-if="rest.length"
      class="grid gap-x-12 py-8 md:grid-cols-2"
    >
      <div
        v-for="(half, index) in restHalves"
        :key="index"
        class="divide-y divide-default"
        :class="index ? 'md:border-l md:border-default md:pl-12 md:-ml-6' : ''"
      >
        <StoryTile
          v-for="story in half"
          :key="story.id"
          :story="story"
          variant="row"
          size="compact"
          class="py-5 first:pt-0 last:pb-0"
        />
      </div>
    </div>
  </div>
</template>
