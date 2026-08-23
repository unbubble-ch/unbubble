<script setup lang="ts">
/**
 * A portrait where Wikimedia Commons has one under a licence we can satisfy,
 * a monogram otherwise.
 *
 * The monogram was the original answer, on the reasoning that we have no licence
 * to anyone's likeness. That holds for photographs in general and not for
 * Commons: these files are published under CC BY or CC BY-SA precisely so they
 * can be reused, on one condition — the author, the licence and a link must
 * travel with the image. The credit is therefore not decoration here, it is the
 * licence being honoured, and a picture arrives with it or does not arrive.
 *
 * Fetching is hand-run and licence-checked upstream (`make people`); anything
 * whose licence we cannot read never reaches this component.
 */
const props = defineProps<{
  name: string
  size?: number
  /** A Commons portrait, only ever passed with the credit its licence needs. */
  image?: { url?: string, author?: string, licence?: string, source?: string } | null
}>()

const failed = ref(false)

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
  <img
    v-if="image?.url && !failed"
    :src="image.url"
    :alt="name"
    :width="size"
    :height="size"
    loading="lazy"
    decoding="async"
    class="shrink-0 rounded-full object-cover ring-1 ring-inset ring-black/10"
    :style="{ width: `${size}px`, height: `${size}px` }"
    :title="`${name} · ${image.author} · ${image.licence}`"
    @error="failed = true"
  >
  <span
    v-else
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
