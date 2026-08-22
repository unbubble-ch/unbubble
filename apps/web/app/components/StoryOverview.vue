<script setup lang="ts">
import type { SynthesisRead } from '~/client'

/**
 * What all the sources agree on, and what none of them covered.
 *
 * Both used to sit above the bubbles with the blind spot in a highlighted box.
 * The box now belongs to the insight: "Was fehlt" is usually one line about a
 * language region, and giving the page's most prominent frame to the least
 * substantial section put the emphasis exactly the wrong way round. It is
 * still here, still above the fold -- just no longer shouting over the
 * comparison it is a footnote to.
 */
defineProps<{ synthesis: SynthesisRead }>()
</script>

<template>
  <div class="space-y-4">
    <div class="space-y-1.5">
      <p class="eyebrow">
        {{ $t('story.sharedFacts') }}
      </p>
      <p class="leading-relaxed text-default">
        {{ synthesis.shared_facts }}
      </p>
    </div>

    <div
      v-if="synthesis.blind_spots"
      class="space-y-1 border-l-2 border-default pl-3"
    >
      <p class="eyebrow">
        {{ $t('story.blindSpots') }}
      </p>
      <p class="text-sm leading-relaxed text-muted">
        {{ synthesis.blind_spots }}
      </p>
    </div>
  </div>
</template>
