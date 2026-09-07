<script setup lang="ts">
/**
 * One figure on the methodology page: a visual and a caption.
 *
 * `source` is optional and carries the sampling date of the two figures that
 * are drawn from a dated export rather than from the request. Figures whose
 * content is the current state of the system say nothing there -- the page
 * already states its own date once, at the top, and repeating "read live"
 * under every picture is a claim about us instead of an explanation of the
 * picture.
 */
defineProps<{
  caption: string
  /** e.g. "Stichprobe vom 31.08.2026", for a figure drawn from a dated sample. */
  source?: string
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
      <p
        v-if="source"
        class="eyebrow"
      >
        {{ source }}
      </p>
    </figcaption>
  </figure>
</template>
