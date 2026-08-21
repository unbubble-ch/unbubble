<script setup lang="ts">
/**
 * A publisher's own icon, hotlinked like the article preview images
 * (CLAUDE.md 8.2): the reader's browser fetches it from the publisher, we
 * never copy or resize it.
 *
 * Falls back to a monogram rather than a generic newspaper glyph when an
 * outlet has no favicon on record, or the hotlink fails — a generic icon
 * would misrepresent the source as much as a stock photo would.
 */
const props = defineProps<{
  src?: string | null
  name: string
  size?: number
}>()

const size = computed(() => props.size ?? 20)
const failed = ref(false)
watch(() => props.src, () => {
  failed.value = false
})

const monogram = computed(() => props.name.trim().charAt(0).toUpperCase() || '?')

/** Deterministic, not random: the same outlet always gets the same tint. */
const tint = computed(() => {
  let hash = 0
  for (const char of props.name) hash = (hash * 31 + char.charCodeAt(0)) % 360
  return `hsl(${hash} 30% 88%)`
})
</script>

<template>
  <span
    class="inline-flex shrink-0 items-center justify-center overflow-hidden rounded-full ring-1 ring-inset ring-black/10"
    :style="{ width: `${size}px`, height: `${size}px` }"
  >
    <img
      v-if="src && !failed"
      :src="src"
      :alt="''"
      loading="lazy"
      class="h-full w-full object-contain"
      @error="failed = true"
    >
    <span
      v-else
      class="flex h-full w-full items-center justify-center font-semibold text-[var(--color-pine-800)]"
      :style="{ backgroundColor: tint, fontSize: `${size * 0.5}px` }"
      aria-hidden="true"
    >{{ monogram }}</span>
  </span>
</template>
