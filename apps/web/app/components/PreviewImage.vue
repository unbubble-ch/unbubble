<script setup lang="ts">
/**
 * A publisher's own preview image, hotlinked.
 *
 * Deliberately a plain <img> rather than <NuxtImg>: the point is that the
 * reader's browser fetches the file from the publisher's server, so the
 * publisher serves it, sees the traffic, and can withdraw it at any time.
 * Proxying or resizing it through us would make a copy, which is the thing we
 * are not doing.
 *
 * When a publisher nominated no image — or the hotlink fails — the fallback is
 * a branded panel, never a stock photograph. A substituted picture would
 * misrepresent the source.
 */
const props = defineProps<{
  src?: string | null
  alt?: string
  ratio?: 'wide' | 'square' | 'tall'
  rounded?: string
}>()

const failed = ref(false)
watch(() => props.src, () => {
  failed.value = false
})

const aspect = computed(() => ({
  wide: 'aspect-[16/10]',
  square: 'aspect-square',
  tall: 'aspect-[4/5]'
}[props.ratio ?? 'wide']))
</script>

<template>
  <div
    :class="[aspect, rounded ?? 'rounded-xl']"
    class="relative overflow-hidden bg-[var(--color-pine-50)] shrink-0"
  >
    <img
      v-if="src && !failed"
      :src="src"
      :alt="alt ?? ''"
      loading="lazy"
      decoding="async"
      class="h-full w-full object-cover"
      @error="failed = true"
    >
    <div
      v-else
      class="flex h-full w-full items-center justify-center bg-[var(--color-pine-50)]"
    >
      <span
        class="headline select-none text-[var(--color-pine-200)] text-[clamp(0.9rem,22cqw,2rem)]"
        aria-hidden="true"
      >unbubble</span>
    </div>
  </div>
</template>

<style scoped>
/* Lets the fallback wordmark scale with the tile rather than the viewport. */
div {
  container-type: inline-size;
}
</style>
