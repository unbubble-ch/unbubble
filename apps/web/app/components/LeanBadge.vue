<script setup lang="ts">
import type { RatingRead } from '~/client'

/**
 * A political-lean badge. perspekt never says an outlet is left or right in
 * its own voice, so the badge always carries the study, the year and the
 * exact measured title in its tooltip (CLAUDE.md 1.3, 3.1).
 */
const props = defineProps<{ rating?: RatingRead | null }>()

const label = computed(() => {
  if (!props.rating) return null
  const value = props.rating.value
  const sign = value > 0 ? '+' : ''
  return `${sign}${Math.round(value)}`
})

const tone = computed(() => {
  if (!props.rating) return 'neutral' as const
  if (props.rating.value <= -20) return 'info' as const
  if (props.rating.value >= 20) return 'warning' as const
  return 'neutral' as const
})
</script>

<template>
  <UTooltip
    v-if="rating"
    :delay-duration="150"
  >
    <UBadge
      :color="tone"
      variant="subtle"
      class="tabular-nums"
    >
      {{ label }}
    </UBadge>
    <template #content>
      <div class="max-w-xs space-y-1 text-xs">
        <p>{{ $t('outlet.accordingTo', { study: rating.citation.study, year: rating.citation.year }) }}</p>
        <p class="text-muted">
          {{ $t('outlet.measuredTitle', { title: rating.citation.measured_title }) }}
        </p>
        <p class="text-muted">
          {{ $t('outlet.leanScale') }}
        </p>
      </div>
    </template>
  </UTooltip>

  <!-- No rating is a fact worth stating, not a gap to paper over. fög scored
       no Italian-language outlets at all. -->
  <UTooltip
    v-else
    :delay-duration="150"
  >
    <UBadge
      color="neutral"
      variant="outline"
    >
      {{ $t('outlet.noRating') }}
    </UBadge>
    <template #content>
      <p class="max-w-xs text-xs">
        {{ $t('outlet.noRatingHint') }}
      </p>
    </template>
  </UTooltip>
</template>
