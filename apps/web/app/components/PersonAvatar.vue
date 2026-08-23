<script setup lang="ts">
/**
 * A monogram, not a photograph.
 *
 * Portraits of named individuals would mean hosting pictures of real people we
 * have no licence to — and unlike a publisher's own og:image, there is no
 * hotlink that is theirs to withdraw. Initials on a deterministic tint give the
 * page the visual rhythm it needs without asserting a likeness.
 */
const props = defineProps<{ name: string, size?: number }>()

const size = computed(() => props.size ?? 40)

const initials = computed(() =>
  props.name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map(part => part[0]?.toUpperCase() ?? '')
    .join('')
)

/** Same person, same colour, every time — never random. */
const tint = computed(() => {
  let hash = 0
  for (const char of props.name) hash = (hash * 31 + char.charCodeAt(0)) % 360
  return `hsl(${hash} 32% 86%)`
})
</script>

<template>
  <span
    class="inline-flex shrink-0 items-center justify-center rounded-full font-semibold text-[var(--color-pine-800)]"
    :style="{
      width: `${size}px`,
      height: `${size}px`,
      backgroundColor: tint,
      fontSize: `${size * 0.36}px`
    }"
    aria-hidden="true"
  >{{ initials }}</span>
</template>
