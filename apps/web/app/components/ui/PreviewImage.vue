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
  ratio?: 'wide' | 'square' | 'tall' | 'banner'
  rounded?: string
  /**
   * How the image fills its frame.
   *
   * `cover` crops to fill, which is right for a tile where every card must be
   * the same height. `contain` shows the whole picture inside a blurred,
   * enlarged copy of itself — the treatment newspapers use for a lead image
   * whose aspect ratio does not match the slot. Publishers nominate og:images
   * at wildly different ratios, so a full-width hero either crops the subject
   * out or leaves bars beside it; this fills the frame without cropping and
   * without inventing anything that is not in the photograph.
   *
   * The backdrop reuses the same URL, so it is one fetch from the publisher,
   * not two: still a hotlink, still no copy of ours (CLAUDE.md 8.2).
   */
  fit?: 'cover' | 'contain'
  /**
   * Set on the one image that is the page's LCP element, and nowhere else.
   *
   * The default of `loading="lazy"` is right for the tiles in a feed and wrong
   * for a hero: the browser defers a lazy image until layout has settled, so
   * lazily loading the largest visible element delays the exact paint Lighthouse
   * measures. `fetchpriority="high"` additionally lets it jump the queue ahead
   * of the favicons and the JS bundle.
   *
   * Marking more than one image priority would put them back in a queue with
   * each other, which is the situation this exists to avoid.
   */
  priority?: boolean
  /**
   * Render nothing at all when the picture fails, instead of the branded
   * panel. For a full-width image on a page, an empty panel where a picture
   * was meant to be is a hole, not a placeholder.
   */
  collapseOnError?: boolean
}>()

const failed = ref(false)
watch(() => props.src, () => {
  failed.value = false
})

/**
 * An eager, server-rendered image can fail before Vue has attached its
 * `error` listener -- the event is gone by the time we hydrate, and the
 * browser shows the alt text over an empty frame. So the state is checked
 * once on mount as well: a complete image with no natural width did not load.
 */
const img = ref<HTMLImageElement | null>(null)
onMounted(() => {
  const el = img.value
  if (el && el.complete && el.naturalWidth === 0) failed.value = true
})

const aspect = computed(() => ({
  wide: 'aspect-[16/10]',
  square: 'aspect-square',
  tall: 'aspect-[4/5]',
  // For a full-width lead image. At 16/10 a hero on a 1050px column is 660px
  // tall and pushes the headline off the first screen, which is the wrong
  // thing to lose.
  banner: 'aspect-[21/9]'
}[props.ratio ?? 'wide']))

const contain = computed(() => props.fit === 'contain')
</script>

<template>
  <div
    v-if="!(failed && collapseOnError)"
    :class="[aspect, rounded ?? 'rounded-xl']"
    class="relative overflow-hidden bg-[var(--color-paper-2)] shrink-0"
  >
    <!-- The blurred backdrop: the same picture, enlarged past the frame so the
         blur has no visible edge, and dimmed a little so it reads as ground
         rather than as a second image competing with the real one. Hidden from
         assistive tech, which should get the photograph once, not twice. -->
    <div
      v-if="src && !failed && contain"
      class="absolute inset-0 scale-110 bg-cover bg-center blur-2xl brightness-90"
      :style="{ backgroundImage: `url(${src})` }"
      aria-hidden="true"
    />
    <img
      v-if="src && !failed"
      ref="img"
      :src="src"
      :alt="alt ?? ''"
      :loading="priority ? 'eager' : 'lazy'"
      :fetchpriority="priority ? 'high' : undefined"
      :decoding="priority ? 'sync' : 'async'"
      class="relative h-full w-full"
      :class="contain ? 'object-contain' : 'object-cover'"
      @error="failed = true"
    >
    <div
      v-else
      class="flex h-full w-full items-center justify-center bg-[var(--color-paper-2)]"
    >
      <span
        class="headline select-none text-[var(--color-ink-200)] text-[clamp(0.9rem,22cqw,2rem)]"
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
