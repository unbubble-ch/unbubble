<script setup lang="ts">
/**
 * Where an archive page sits: Archiv › Dezember 2026 › 10.
 *
 * In the place and the type of the eyebrow every other page opens with, so
 * the page keeps the site's rhythm and the path is the label. The last step is
 * the page itself and is not a link.
 */
defineProps<{ items: { label: string, to?: string }[] }>()
</script>

<template>
  <nav :aria-label="$t('archive.path')">
    <ol class="eyebrow flex flex-wrap items-baseline gap-x-2 gap-y-1">
      <li
        v-for="(item, index) in items"
        :key="item.label"
        class="flex items-baseline gap-x-2"
      >
        <span
          v-if="index"
          aria-hidden="true"
        >›</span>
        <NuxtLink
          v-if="item.to"
          :to="item.to"
          class="hover:text-default hover:underline underline-offset-3"
        >
          {{ item.label }}
        </NuxtLink>
        <span
          v-else
          aria-current="page"
          class="text-default"
        >{{ item.label }}</span>
      </li>
    </ol>
  </nav>
</template>
