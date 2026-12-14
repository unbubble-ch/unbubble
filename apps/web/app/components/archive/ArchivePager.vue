<script setup lang="ts">
/**
 * The archive's step back and step forward: the nearest earlier and later
 * month or day that has stories, each named by its date.
 *
 * Named rather than «zurück» and «weiter», because the nearest day with
 * stories is not always the neighbouring calendar day, and a reader should
 * see where the step leads before taking it. A side with nowhere to go is
 * left empty rather than drawn as a disabled control.
 */
defineProps<{
  previous: { label: string, to: string } | null
  next: { label: string, to: string } | null
  previousLabel: string
  nextLabel: string
}>()
</script>

<template>
  <nav
    v-if="previous || next"
    class="grid grid-cols-2 gap-6 text-note"
  >
    <div>
      <NuxtLink
        v-if="previous"
        :to="previous.to"
        rel="prev"
        class="group inline-flex flex-col gap-0.5"
      >
        <span class="text-micro text-muted">← {{ previousLabel }}</span>
        <span class="font-semibold group-hover:underline underline-offset-3">{{ previous.label }}</span>
      </NuxtLink>
    </div>
    <div class="text-right">
      <NuxtLink
        v-if="next"
        :to="next.to"
        rel="next"
        class="group inline-flex flex-col items-end gap-0.5"
      >
        <span class="text-micro text-muted">{{ nextLabel }} →</span>
        <span class="font-semibold group-hover:underline underline-offset-3">{{ next.label }}</span>
      </NuxtLink>
    </div>
  </nav>
</template>
