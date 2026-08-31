<script setup lang="ts">
/**
 * One live statistic, called out inline in the key-figures strip.
 *
 * Deliberately plain -- a number and a label, tabular-nums so a row of them
 * lines up -- because the point of this component is that the value came from
 * `props.value` a moment ago, not that it looks impressive.
 */
defineProps<{
  value: string | number
  label: string
}>()
</script>

<template>
  <div class="tile">
    <p class="text-2xl font-semibold tabular-nums sm:text-3xl">
      {{ value }}
    </p>
    <p class="eyebrow mt-1">
      {{ label }}
    </p>
  </div>
</template>
