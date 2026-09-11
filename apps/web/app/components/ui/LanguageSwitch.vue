<script setup lang="ts">
import type { Locale } from '#shared/domain/locales'
/**
 * The three languages as three words, the current one in ink.
 *
 * A select menu hid the product's premise behind a chevron. Three visible
 * words say it at a glance -- this site exists in all three, and the other two
 * are one click away -- and the switch lands on the same page in the other
 * language, which is what language-neutral story slugs are for.
 */

defineProps<{
  locale: string
  locales: { label: string, value: Locale }[]
}>()

const emit = defineEmits<{ change: [code: Locale] }>()
</script>

<template>
  <!-- A navigation landmark rather than a labelled group of buttons: each word
       leads to the same page in another language, and a reader using a screen
       reader can jump straight to it. -->
  <nav
    class="flex items-center gap-1 text-sm"
    :aria-label="$t('nav.language')"
  >
    <template
      v-for="(item, index) in locales"
      :key="item.value"
    >
      <span
        v-if="index"
        class="text-dimmed"
        aria-hidden="true"
      >·</span>
      <button
        type="button"
        class="rounded-sm px-1 transition-colors"
        :class="item.value === locale ? 'font-semibold text-default' : 'text-muted hover:text-default'"
        :aria-current="item.value === locale ? 'true' : undefined"
        :lang="item.value"
        @click="emit('change', item.value)"
      >
        {{ item.label }}
      </button>
    </template>
  </nav>
</template>
