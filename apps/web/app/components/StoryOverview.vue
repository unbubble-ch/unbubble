<script setup lang="ts">
import type { SynthesisRead } from '~/client'

/**
 * What all the sources agree on. Four to eight sentences, and the first thing
 * on the page.
 *
 * It has to stand alone: the reader has read none of the articles, so this is
 * where they find out what happened before being told who framed it how. The
 * insight follows underneath, which is the order a reader needs rather than the
 * order that flatters the analysis.
 *
 * The blind-spot section used to sit here in a highlighted box. It is gone from
 * the top: one line about a language region was crowding out the two things
 * this page is actually for. It is still generated and still validated, so it
 * can come back somewhere quieter.
 */
defineProps<{ synthesis: SynthesisRead }>()
</script>

<template>
  <div class="space-y-1.5">
    <p class="eyebrow">
      {{ $t('story.sharedFacts') }}
    </p>
    <p class="text-lg leading-relaxed text-default">
      {{ synthesis.shared_facts }}
    </p>
  </div>
</template>
