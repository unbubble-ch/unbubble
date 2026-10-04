<script setup lang="ts">
/**
 * « · 3 Einordnungen» after a card's newsroom count: how many pieces the
 * story page labels «Einordnung» (`useCommentaryCount`). Renders nothing
 * when there are none.
 *
 * Set in the body-text ink rather than the meta row's grey, so a story that
 * carries perspectives stands apart while scrolling, without a colour or an
 * icon. Marker yellow was tried and rejected: on this site it means that
 * something is missing (blind spots, silent regions), and the one accent
 * should not carry the opposite meaning as well. One component for every
 * card type, so the label looks the same everywhere.
 */
const props = defineProps<{
  story: { commentary_count?: number | null }
  /** On a tile with no newsroom count to follow, so no leading « · ». */
  standalone?: boolean
  /** On the ink band, where body-text ink would vanish: full strength of the band's own colour. */
  onDark?: boolean
}>()

const label = useCommentaryCount(() => props.story)
</script>

<template>
  <template v-if="label">
    {{ standalone ? '' : ' · ' }}<span :class="onDark ? 'text-current' : 'text-default'">{{ label }}</span>
  </template>
</template>
