<script setup lang="ts">
import type { SynthesisRead } from '~/client'

/**
 * The short part of a story: what everyone agrees on, and who is missing.
 *
 * Kept out of the tabs below and deliberately brief. It is what orients a
 * reader before they choose between reading the framings and reading the
 * originals, and the blind spot is the thing no aggregator shows, so neither
 * belongs behind a click.
 */
defineProps<{ synthesis: SynthesisRead }>()
</script>

<template>
  <div class="space-y-5">
    <p class="text-lg leading-relaxed text-default">
      {{ synthesis.shared_facts }}
    </p>

    <!-- The section that makes this unbubble rather than an aggregator. -->
    <div class="rounded-xl border border-default bg-[var(--color-pine-50)] p-4">
      <p class="eyebrow mb-1">
        {{ $t('story.blindSpots') }}
      </p>
      <p class="text-sm leading-relaxed text-default">
        {{ synthesis.blind_spots }}
      </p>
    </div>
  </div>
</template>
