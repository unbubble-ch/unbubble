<script setup lang="ts">
/**
 * The methodology page's first figure: the stations an article passes on its
 * way from a publisher's feed to the front page.
 *
 * Drawn in HTML rather than SVG on purpose. German step descriptions are long
 * and reflow differently at every width, and a numbered list with a connecting
 * rule survives that; a hand-placed SVG flow does not. The ink square with a
 * number in it is the same mark `.section-tag` uses, so the figure reads as
 * part of the page rather than as a diagram pasted into it.
 */
defineProps<{
  steps: { title: string, detail: string, note?: string }[]
}>()
</script>

<template>
  <ol class="space-y-0">
    <li
      v-for="(step, index) in steps"
      :key="step.title"
      class="pipeline-step"
      :class="{ 'pipeline-step--last': index === steps.length - 1 }"
    >
      <span
        class="pipeline-number"
        aria-hidden="true"
      >{{ index + 1 }}</span>
      <div class="min-w-0 pb-6">
        <div class="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <h4 class="headline text-lg">
            {{ step.title }}
          </h4>
          <span
            v-if="step.note"
            class="eyebrow"
          >{{ step.note }}</span>
        </div>
        <p class="mt-1 text-sm leading-relaxed text-muted">
          {{ step.detail }}
        </p>
      </div>
    </li>
  </ol>
</template>

<style scoped>
.pipeline-step {
  position: relative;
  padding-left: 2.75rem;
}

.pipeline-step::before {
  content: '';
  position: absolute;
  left: 0.84rem;
  top: 0.25rem;
  bottom: 0;
  width: 1px;
  background: var(--color-hairline);
}

.pipeline-step--last::before {
  display: none;
}

.pipeline-step--last > div {
  padding-bottom: 0;
}

.pipeline-number {
  position: absolute;
  left: 0;
  top: 0;
  display: grid;
  place-items: center;
  width: 1.75rem;
  height: 1.75rem;
  background: var(--color-ink-950);
  color: var(--color-paper);
  font-size: 12px;
  font-weight: 600;
  line-height: 1;
}
</style>
