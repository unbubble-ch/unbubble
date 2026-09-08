<script setup lang="ts">
defineProps<{
  title: string
  hint: string
  unit: string
}>()
</script>

<template>
  <figure class="space-y-5 rounded-xl border border-default bg-elevated/25 p-5 sm:p-6">
    <figcaption class="space-y-2">
      <div class="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <h3 class="headline text-lg">
          {{ title }}
        </h3>
        <p class="eyebrow rounded-full border border-default px-2.5 py-1 text-muted">
          {{ $t('balance.unitLabel') }}: <span class="text-default">{{ unit }}</span>
        </p>
      </div>
      <p class="max-w-2xl text-sm leading-relaxed text-muted">
        {{ hint }}
      </p>
    </figcaption>
    <slot />
  </figure>
</template>
