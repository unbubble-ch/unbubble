<script setup lang="ts">
/**
 * One figure on the methodology page: a visual, a caption and where the
 * numbers in it came from.
 *
 * The source line is not decorative. The page's whole argument is that a
 * reader can check every claim against the running system, so a figure with
 * no stated source is exactly the kind of unattributed assertion CLAUDE.md 1.3
 * forbids everywhere else on the site -- this is that rule applied to the
 * page about the rule.
 */
defineProps<{
  caption: string
  /** e.g. "Live von GET /outlets" or "Gemessen am 24./25. August 2026". */
  source: string
}>()
</script>

<template>
  <figure class="tile space-y-3">
    <div class="overflow-x-auto">
      <slot />
    </div>
    <figcaption class="space-y-1 text-sm text-muted">
      <p class="leading-relaxed">
        {{ caption }}
      </p>
      <p class="eyebrow">
        {{ source }}
      </p>
    </figcaption>
  </figure>
</template>
