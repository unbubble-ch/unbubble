<script setup lang="ts">
/**
 * Read an article inline, without leaving unbubble — where the publisher
 * allows it.
 *
 * Only six of the eleven launch outlets serve their article pages without an
 * `X-Frame-Options` or `Content-Security-Policy: frame-ancestors` header that
 * refuses third-party framing (seeds/outlets.yaml records which, checked by
 * hand against a real article URL per outlet). For the other five the browser
 * itself would refuse to render the frame, so this component renders nothing
 * at all rather than an iframe that would come back blank — a blank box reads
 * as broken, not as "not available".
 *
 * The frame is opt-in and closed by default: outbound to the original is
 * still the primary action on every row (CLAUDE.md 1.3, 8.2), and loading a
 * publisher's page also means the reader's browser talks to that publisher's
 * server directly, with that site's own cookies and trackers — worth a click,
 * not worth doing silently on page load for every source in a story.
 */
const props = defineProps<{
  url: string
  embeddable: boolean
  outletName: string
}>()

const open = ref(false)
</script>

<template>
  <div v-if="props.embeddable">
    <button
      type="button"
      class="inline-flex items-center gap-1 text-xs font-medium text-primary-700 hover:underline"
      :aria-expanded="open"
      @click="open = !open"
    >
      <UIcon
        :name="open ? 'i-lucide-chevron-up' : 'i-lucide-app-window'"
        class="size-3.5"
      />
      {{ open ? $t('story.embedClose') : $t('story.embedOpen', { outlet: props.outletName }) }}
    </button>

    <div
      v-if="open"
      class="mt-2 space-y-1"
    >
      <iframe
        :src="props.url"
        :title="props.outletName"
        loading="lazy"
        referrerpolicy="no-referrer"
        sandbox="allow-scripts allow-same-origin allow-popups allow-forms allow-popups-to-escape-sandbox"
        class="h-[480px] w-full rounded-lg border border-default bg-[var(--color-surface)]"
      />
      <p class="text-[11px] text-muted">
        {{ $t('story.embedNotice', { outlet: props.outletName }) }}
      </p>
    </div>
  </div>
</template>
