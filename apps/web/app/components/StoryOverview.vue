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
    <div class="space-y-1.5">
      <p class="eyebrow">
        {{ $t('story.sharedFacts') }}
      </p>
      <p class="text-lg leading-relaxed text-default">
        {{ synthesis.shared_facts }}
      </p>
    </div>

    <!-- The section that makes this unbubble rather than an aggregator, so it
         gets a mark of its own rather than the eyebrow every other section
         uses. -->
    <div class="flex gap-3 rounded-xl border border-default bg-[var(--color-pine-50)] p-4">
      <UIcon
        name="i-lucide-search"
        class="mt-0.5 size-4 shrink-0 text-[var(--color-pine-600)]"
      />
      <div class="space-y-1">
        <p class="eyebrow">
          {{ $t('story.blindSpots') }}
        </p>
        <p class="text-sm leading-relaxed text-default">
          {{ synthesis.blind_spots }}
        </p>
      </div>
    </div>
  </div>
</template>
