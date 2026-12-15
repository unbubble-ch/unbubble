<script setup lang="ts">
import { filmSources } from '#shared/domain/film'
import { isLocale } from '#shared/domain/locales'

/**
 * The welcome film in the reader's language, with the browser's own controls.
 *
 * It does not start by itself. A browser lets a film with sound start only
 * after a click on the page, and an attempt that the browser refuses leaves a
 * still frame with no play button in some of them. `autoplay` asks the player
 * to try anyway once a click has opened it (the modal).
 */
const props = withDefaults(defineProps<{ autoplay?: boolean }>(), { autoplay: false })

const { t, locale } = useI18n()
const sources = computed(() => filmSources(isLocale(locale.value) ? locale.value : 'de'))
const video = ref<HTMLVideoElement>()

onMounted(() => {
  // A refused start is not an error: the controls are there to press.
  if (props.autoplay) video.value?.play().catch(() => {})
})
</script>

<template>
  <video
    ref="video"
    :key="sources.video"
    class="aspect-video w-full bg-[var(--ui-bg-muted)]"
    :src="sources.video"
    :poster="sources.poster"
    :aria-label="t('about.filmLabel')"
    controls
    playsinline
    preload="metadata"
  />
</template>
