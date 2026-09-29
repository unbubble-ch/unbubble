<script setup lang="ts">
import { useClipboard, useShare } from '@vueuse/core'

/**
 * Pass this story's page on.
 *
 * Not in tension with the outbound link being the page's primary action
 * (docs/product.md 1.3): what gets shared is unbubble's comparison, and whoever opens
 * it lands on the same outbound links. For a product whose distribution is word
 * of mouth across three language regions, the share is upstream of the click,
 * not a competitor to it.
 *
 * Two mechanisms, one control. `useShare` opens the operating system's own
 * sheet, which is what a phone reader expects and the only route into a
 * messenger; `useClipboard` copies the link, which is what a desktop browser
 * without the Web Share API can do. Both report their own support, so nothing
 * renders a button that would do nothing.
 *
 * Wrapped in `<ClientOnly>` because the support checks alone did not hold: the
 * server rendered the comment placeholder of a false `v-if` while the client's
 * hydration render already wanted the button, and Vue reported a node mismatch
 * on every story page. Relying on `isSupported` being false until mount put the
 * correctness of the whole page's hydration inside a composable's timing;
 * `<ClientOnly>` states the same intent in a way the renderer enforces. It is
 * also why this control is not part of the server-rendered page a crawler
 * indexes.
 */
const props = defineProps<{ title: string }>()

const { t } = useI18n()

// The canonical, locale-prefixed URL of the page as the reader sees it, so a
// shared link opens in the language it was shared from. Derived from the route
// rather than read once off `window`: a computed over `window.location` has no
// reactive dependency, so it would freeze to whichever story the component
// first rendered and quietly share the wrong link the day someone gives
// `<NuxtPage>` a page key.
const route = useRoute()
const requestUrl = useRequestURL()
//
// `utm_source=share` marks the visits a share brings back, which is the only
// way to tell word of mouth from someone typing the address. It is the query
// Umami's UTM report already reads, and the canonical link ignores the query,
// so the page stays one page to a crawler.
const url = computed(() => {
  const shared = new URL(route.fullPath, requestUrl.origin)
  shared.searchParams.set('utm_source', 'share')
  return shared.href
})

const { share, isSupported: canShare } = useShare(() => ({
  title: props.title,
  url: url.value
}))

const { copy, copied, isSupported: canCopy } = useClipboard({ legacy: false })

const label = computed(() => (copied.value ? t('story.linkCopied') : t('story.share')))

/**
 * `isSupported` only reports that `navigator.canShare` exists, not that this
 * payload is shareable -- when the browser declines it, `useShare` resolves
 * without doing anything at all. Falling through to the clipboard means the
 * button always does something rather than rendering as a dead control.
 *
 * The rejection is swallowed on purpose: dismissing the OS share sheet is how
 * the API reports "no thanks", and an `AbortError` on every cancel is the most
 * common interaction there is, not an error worth reporting.
 */
async function pass() {
  // `navigator.share` resolves with `undefined` on success, so its return
  // value cannot distinguish "shared" from "declined" -- the payload has to be
  // tested up front instead.
  const data = { title: props.title, url: url.value }
  if (canShare.value && navigator.canShare?.(data)) {
    try {
      await share()
      track('share', { method: 'native' })
    } catch {
      // Dismissing the sheet rejects with AbortError. That is the reader
      // saying no, not a failure to report.
    }
    return
  }
  if (canCopy.value) {
    await copy(url.value)
    track('share', { method: 'copy' })
  }
}
</script>

<template>
  <ClientOnly>
    <UButton
      v-if="canShare || canCopy"
      type="button"
      variant="ghost"
      color="neutral"
      size="xs"
      :icon="copied ? 'i-lucide-check' : 'i-lucide-share-2'"
      :label="label"
      :aria-label="label"
      class="shrink-0 normal-case tracking-normal"
      @click="pass()"
    />
  </ClientOnly>
</template>
