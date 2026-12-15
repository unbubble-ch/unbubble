<script setup lang="ts">
import { useLocalStorage } from '@vueuse/core'
import { FILM_QUERY } from '#shared/domain/film'

/**
 * The welcome film over the front page, for a reader who arrives with
 * `?video` in the link.
 *
 * It opens once. Closing it is remembered in this browser, and the parameter
 * is taken out of the address, so neither going back to the front page nor
 * reloading it brings the film up again. The film is not lost: the /about page
 * carries it, linked from the footer.
 *
 * The remembered close lives in `localStorage` only, like the read marks: no
 * cookie, nothing sent anywhere. It is read after mount, so the server always
 * renders the page without the modal and hydration never depends on it.
 */
const KEY = 'unbubble_film_seen'

const route = useRoute()
const router = useRouter()
const seen = useLocalStorage<boolean>(KEY, false, { initOnMounted: true, writeDefaults: false })
const open = ref(false)

onMounted(() => {
  if (FILM_QUERY in route.query && !seen.value) open.value = true
})

watch(open, (now, before) => {
  if (before && !now) {
    seen.value = true
    const query = Object.fromEntries(Object.entries(route.query).filter(([key]) => key !== FILM_QUERY))
    router.replace({ query })
  }
})
</script>

<template>
  <UModal
    v-model:open="open"
    :title="$t('about.filmLabel')"
    :ui="{ content: 'max-w-5xl', body: 'p-0 sm:p-0' }"
  >
    <template #body>
      <WelcomeFilm autoplay />
    </template>
  </UModal>
</template>
