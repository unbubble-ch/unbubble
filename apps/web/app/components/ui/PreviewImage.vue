<script setup lang="ts">
/**
 * A publisher's own preview image, hotlinked, with the credit that permits it.
 *
 * Deliberately a plain <img> rather than <NuxtImg>: the point is that the
 * reader's browser fetches the file from the publisher's server, so the
 * publisher serves it, sees the traffic, and can withdraw it at any time.
 * Proxying or resizing it through us would make a copy, which is the thing we
 * are not doing.
 *
 * It takes the whole `PreviewImage` rather than a URL so that the credit cannot
 * be dropped by a caller that only wanted a picture. A press photo is usually
 * the agency's work and not the outlet's, so no outlet can permit it on the
 * agency's behalf; naming the photographer is what distinguishes showing a
 * preview from appropriating a photograph, and the API omits the image
 * entirely when its page stated no credit we could read.
 *
 * The story link is taken here rather than wrapped around the component. The
 * credit sits *on* the picture and carries an outbound link of its own, and
 * anchors do not nest -- so the two links are siblings inside the frame, the
 * story link covering the picture beneath the credit. It is hidden from
 * assistive technology and the tab order on purpose: every caller already
 * links its headline to the same story, and a second link to one destination
 * is noise to a screen reader rather than a convenience.
 *
 * With no image — none nominated, none creditable, or the hotlink failed — this
 * renders nothing at all. It used to fall back to a branded panel everywhere; a
 * tile carrying our own wordmark where a photograph belongs reads as an
 * unfinished page rather than as a deliberate absence (owner, 2026-09-12).
 * `placeholder` asks for that panel back, and exists for one case: a symmetric
 * row where the other tile does have a picture. There an empty column is the
 * more conspicuous flaw, so the wordmark is the lesser one. A stock photograph
 * was never an option either way: substituting one would misrepresent the
 * source.
 */
import type { OutletRead, PreviewImage } from '~/client'

const props = defineProps<{
  image?: PreviewImage | null
  alt?: string
  ratio?: 'wide' | 'square' | 'tall' | 'banner'
  rounded?: string
  /** Where the picture itself leads: the story page, normally. */
  to?: string
  /**
   * Fill the height given by the parent instead of holding a ratio.
   *
   * For the hero, whose image column stands beside a text column of unknown
   * height: a fixed ratio there leaves the picture short of the headline block
   * and the panel looks unfinished. Every other use wants a ratio, so that a
   * row of tiles has one baseline rather than one per publisher's og:image.
   */
  fill?: boolean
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
   * not two: still a hotlink, still no copy of ours (docs/product.md 8.2).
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
   * Keep the frame when there is no picture, showing the wordmark.
   *
   * Only for a tile whose neighbour in the same row has one: an empty column
   * beside a photograph reads as a broken layout, where two empty columns read
   * as a text row. Never set it on a tile that stands alone.
   */
  placeholder?: boolean
  /** The story's newsrooms, so a click on the credit counts against the right one. */
  outlets?: readonly OutletRead[]
}>()

const src = computed(() => props.image?.url ?? null)
const outlet = computed(() => props.outlets?.find(o => o.slug === props.image?.outlet_slug))

const failed = ref(false)
watch(src, () => {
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

/** A real picture: the credit and the outbound link belong to this state only. */
const shown = computed(() => Boolean(props.image && !failed.value))

/** The frame is drawn for a picture, or to hold a symmetric row's shape. */
const framed = computed(() => shown.value || Boolean(props.placeholder))
</script>

<template>
  <figure
    v-if="framed"
    class="m-0 min-w-0"
    :class="fill ? 'h-full' : ''"
  >
    <div
      :class="[fill ? 'h-full' : aspect, rounded ?? 'rounded-xl']"
      class="halftone relative overflow-hidden bg-paper-2 shrink-0"
    >
      <!-- The blurred backdrop: the same picture, enlarged past the frame so
           the blur has no visible edge, and dimmed a little so it reads as
           ground rather than as a second image competing with the real one.
           Hidden from assistive tech, which should get the photograph once,
           not twice. -->
      <div
        v-if="shown && contain"
        class="absolute inset-0 scale-110 bg-cover bg-center blur-2xl brightness-90"
        :style="{ backgroundImage: `url(${src})` }"
        aria-hidden="true"
      />
      <img
        v-if="shown"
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
      <!-- Holds the row's shape when the neighbouring tile has a picture. No
           credit and no outbound link: there is nothing here to attribute. -->
      <div
        v-if="!shown"
        class="flex h-full w-full items-center justify-center bg-paper-2"
      >
        <span
          class="headline select-none text-ink-200 text-[clamp(0.9rem,22cqw,2rem)]"
          aria-hidden="true"
        >unbubble</span>
      </div>

      <!-- Covers the picture so it is clickable, and sits below the credit so
           the credit's own link wins the corner it occupies. -->
      <NuxtLink
        v-if="to"
        :to="to"
        class="absolute inset-0 z-20"
        aria-hidden="true"
        tabindex="-1"
      />

      <!-- Whose photograph this is, and whose article it ran with, printed on
           the picture the way a newspaper prints it. Ink on the image rather
           than under it: beneath a tile it read as a second kicker competing
           with the real one. The credit links out, so the largest element on
           the page sends readers to the newsroom that paid for the photograph
           rather than only further inward (docs/product.md 1.3). -->
      <figcaption
        v-if="image"
        class="absolute bottom-0 right-0 z-30 flex max-w-[85%] flex-wrap
               items-baseline justify-end gap-x-1.5 bg-ink-950/85 px-2 py-1
               text-micro leading-snug"
      >
        <span class="text-paper">{{ image.outlet_name }}</span>
        <span
          aria-hidden="true"
          class="text-ink-500"
        >·</span>
        <OutboundLink
          :href="image.article_url"
          :outlet="outlet"
          placement="photo-credit"
          rel="noopener nofollow"
          class="min-w-0 break-words text-ink-300 hover:text-paper hover:underline decoration-1 underline-offset-2"
        >
          {{ image.credit }}
        </OutboundLink>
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
