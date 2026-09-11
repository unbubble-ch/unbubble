<script setup lang="ts">
import { formatLean, leanRating } from '#shared/domain/spectrum'
import type { OutletRead } from '~/client'

const props = defineProps<{
  outlets?: readonly OutletRead[] | null
}>()

const { t } = useI18n()

/** One representative masthead per newsroom, preferring a measured value over
 * an editorial classification when a shared desk has both. */
const choices = computed(() => {
  const byNewsroom = new Map<string, OutletRead[]>()
  for (const outlet of props.outlets ?? []) {
    const rows = byNewsroom.get(outlet.newsroom.id) ?? []
    rows.push(outlet)
    byNewsroom.set(outlet.newsroom.id, rows)
  }
  const rank = (outlet: OutletRead) => {
    const rating = leanRating(outlet)
    if (rating?.value != null) return 2
    if (rating?.side || outlet.lean) return 1
    return 0
  }
  return [...byNewsroom.values()]
    .map(rows => [...rows].sort((a, b) => rank(b) - rank(a))[0]!)
    .sort((a, b) => a.name.localeCompare(b.name, 'de-CH'))
})

const selectedNewsroom = ref<string | null>(null)
watchEffect(() => {
  if (choices.value.some(outlet => outlet.newsroom.id === selectedNewsroom.value)) return
  selectedNewsroom.value
    = choices.value.find(outlet => outlet.slug === 'woz')?.newsroom.id
      ?? choices.value[0]?.newsroom.id
      ?? null
})

const selected = computed(() =>
  choices.value.find(outlet => outlet.newsroom.id === selectedNewsroom.value)
)
const others = computed(() =>
  (props.outlets ?? []).filter(outlet => outlet.newsroom.id !== selectedNewsroom.value)
)
const selectedPosition = computed(() => {
  const outlet = selected.value
  if (!outlet) return ''
  const rating = leanRating(outlet)
  if (rating?.value != null) {
    return `${formatLean(rating.value)} · ${rating.citation.study} (${rating.citation.year})`
  }
  if (rating?.side || outlet.lean) {
    const side = t(`coverage.${rating?.side ?? outlet.lean}`)
    return `${side} · ${t('spectrum.editorial')}`
  }
  return t('spectrum.unmeasured')
})
</script>

<template>
  <div class="space-y-5">
    <label class="flex flex-wrap items-center gap-3 text-sm">
      <span class="font-semibold">{{ $t('paper.einstufungen.chooseOutlet') }}</span>
      <select
        v-model="selectedNewsroom"
        class="min-w-0 flex-1 rounded-md border border-default bg-paper px-3 py-2 text-sm sm:max-w-xs"
      >
        <option
          v-for="outlet in choices"
          :key="outlet.newsroom.id"
          :value="outlet.newsroom.id"
        >
          {{ outlet.name }}
        </option>
      </select>
    </label>

    <div
      v-if="selected"
      class="space-y-3 pb-3"
    >
      <p class="eyebrow">
        {{ selected.name }} · <span class="font-medium normal-case tracking-normal">{{ selectedPosition }}</span>
      </p>
      <LeanSpectrum
        :outlets="[selected]"
        :ghosts="others"
        :highlight="selected.newsroom.id"
        size="lg"
        labels
        tray
      />
    </div>
  </div>
</template>
