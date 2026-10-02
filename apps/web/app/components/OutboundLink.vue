<script setup lang="ts">
import type { CardOutlet } from '~/client'
import type { OutboundPlacement } from '~/composables/useAnalytics'

/**
 * A link out to a newsroom's article: the product's primary call to action
 * (docs/product.md 1.3), so every one of them is the same element.
 *
 * Two things happen on a click, and both used to be repeated by hand at each
 * link, with some links doing neither: the article is marked read in the
 * reader's own browser, and the click is counted, anonymously, against the
 * newsroom it went to. Middle-click opens a tab too and counts; right-click
 * only opens a menu and does not.
 *
 * `outlet` is optional because a link can be rendered before its newsroom is
 * known to the page; such a click still opens and still marks read, it is only
 * not counted, since a click with no newsroom answers none of the questions
 * the count exists for.
 */
const props = defineProps<{
  href: string
  outlet?: CardOutlet
  placement: OutboundPlacement
  /** The article, when the link is to one the page knows by id. */
  article?: { id?: string, language?: string | null, paywalled?: boolean | null, is_opinion?: boolean | null }
}>()

const { locale } = useI18n()
const route = useRoute()
const { markArticle } = useReadMarks()

function open(event: MouseEvent) {
  if (event.type === 'auxclick' && event.button !== 1) return
  if (props.article?.id) markArticle(props.article.id)
  if (!props.outlet) return
  const story = typeof route.params.slug === 'string' && route.path.includes('/story/') ? route.params.slug : undefined
  track('outbound', outboundPayload(props.outlet, props.placement, locale.value, props.article, story))
}
</script>

<template>
  <a
    :href="href"
    target="_blank"
    rel="noopener"
    @click="open"
    @auxclick="open"
  ><slot /></a>
</template>
