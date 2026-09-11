<script setup lang="ts">
/**
 * The table of contents for a long, section-numbered page.
 *
 * Plain anchor links, no scroll-spy: a research paper's TOC is a map you
 * consult and then leave, not a widget that needs to track where you are.
 * Sticky on wide screens only -- on a phone it would either cover the text or
 * need its own scroll container, and a normal in-flow block reads better
 * there anyway.
 */
defineProps<{
  heading: string
  items: { id: string, label: string }[]
}>()
</script>

<template>
  <nav
    class="space-y-2 lg:sticky lg:top-8"
    :aria-label="heading"
  >
    <p class="eyebrow">
      {{ heading }}
    </p>
    <ul class="space-y-1.5 text-sm">
      <li
        v-for="item in items"
        :key="item.id"
      >
        <a
          :href="`#${item.id}`"
          class="text-muted transition-colors hover:text-default hover:underline"
        >{{ item.label }}</a>
      </li>
    </ul>
  </nav>
</template>
