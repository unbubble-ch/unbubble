<script setup lang="ts">
/**
 * A story's self-hosted WebP editorial illustration (45° AM halftone ink on a
 * transparent background). Sits directly on the page's `--color-paper` with
 * `object-contain` so nothing is ever cropped by the tile's aspect ratio.
 *
 * Publisher photographs are never hotlinked or rehosted (docs/legal.md 2.2b).
 * When a story does not have an illustration yet, this renders nothing unless
 * `placeholder` is requested for a symmetric two-card row.
 */
const props = defineProps<{
  src?: string | null
  alt?: string
  ratio?: 'wide' | 'square' | 'tall' | 'banner'
  rounded?: string
  /** Where the picture itself leads: the story page, normally. */
  to?: string
  /** Fill the height given by the parent instead of holding a ratio (hero). */
  fill?: boolean
  /** Set on the page's single LCP element (hero) and nowhere else. */
  priority?: boolean
  /** Keep the frame when a neighbouring tile in the same row has a picture. */
  placeholder?: boolean
}>()

const failed = ref(false)
watch(() => props.src, () => {
  failed.value = false
})

const img = ref<HTMLImageElement | null>(null)
onMounted(() => {
  const el = img.value
  if (el && el.complete && el.naturalWidth === 0) failed.value = true
})

const aspect = computed(() => ({
  wide: 'aspect-[16/10]',
  square: 'aspect-square',
  tall: 'aspect-[4/5]',
  banner: 'aspect-[21/9]'
}[props.ratio ?? 'wide']))

const shown = computed(() => Boolean(props.src && !failed.value))
const framed = computed(() => shown.value || Boolean(props.placeholder))
</script>

<template>
  <figure
    v-if="framed"
    class="m-0 min-w-0"
    :class="fill ? 'h-full' : ''"
  >
    <div
      :class="[fill ? 'h-full' : aspect, rounded ?? 'rounded-none']"
      class="relative overflow-hidden bg-transparent shrink-0"
    >
      <img
        v-if="shown"
        ref="img"
        :src="src ?? undefined"
        :alt="alt ?? ''"
        :loading="priority ? 'eager' : 'lazy'"
        :fetchpriority="priority ? 'high' : undefined"
        :decoding="priority ? 'sync' : 'async'"
        class="relative h-full w-full object-contain"
        @error="failed = true"
      >
      <div
        v-if="!shown"
        class="flex h-full w-full items-center justify-center bg-paper-2"
      >
        <span
          class="headline select-none text-ink-200 text-[clamp(0.9rem,22cqw,2rem)]"
          aria-hidden="true"
        >unbubble</span>
      </div>

      <NuxtLink
        v-if="to"
        :to="to"
        class="absolute inset-0 z-20"
        aria-hidden="true"
        tabindex="-1"
      />

      <figcaption
        v-if="shown"
        class="absolute bottom-0 right-0 z-30 bg-paper/85 px-1.5 py-0.5 text-micro text-ink-400"
      >
        KI-Illustration
      </figcaption>
    </div>
  </figure>
</template>

<style scoped>
/* Lets the placeholder wordmark scale with the tile rather than the viewport. */
figure > div {
  container-type: inline-size;
}
</style>
