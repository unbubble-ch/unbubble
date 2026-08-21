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
 * `referrerpolicy` stays permissive on purpose — the publisher should be able
 * to see that the request came from unbubble.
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
    class="overflow-hidden bg-elevated shrink-0"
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
    <!-- No stock substitute when a publisher nominated no image: an invented
         picture would misrepresent the source. -->
    <div
      v-else
      class="h-full w-full bg-[var(--color-pine-50)]"
    />
  </div>
</template>
