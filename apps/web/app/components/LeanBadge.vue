<script setup lang="ts">
import type { RatingRead } from '~/client'

/**
 * A political-lean badge. unbubble never says an outlet is left or right in
 * its own voice, so the badge always carries the study, the year and the
 * exact measured title in its tooltip (CLAUDE.md 1.3, 3.1).
 */
const props = defineProps<{ rating?: RatingRead | null }>()
const { t } = useI18n()

/**
 * A classification carries a side and no number, and the badge has to look
 * different because of it.
 *
 * A row showing "links" in the same shape as "-80" would present unbubble's own
 * judgement as a measurement, which spends the one thing the fög sourcing buys:
 * the answer to "who are you to call the NZZ right-leaning" is "we do not, the
 * study does" (CLAUDE.md 1.3). That answer has to stay true of every badge that
 * looks measured, so the ones that are not say so on their face -- in outline
 * rather than filled, with the word rather than a figure, and with the tooltip
 * naming us as the source.
 */
const editorial = computed(() => Boolean(props.rating && props.rating.value == null))

const label = computed(() => {
  const rating = props.rating
  if (!rating) return null
  if (rating.value == null) return rating.side ? t(`coverage.${rating.side}`) : null
  const sign = rating.value > 0 ? '+' : ''
  return `${sign}${Math.round(rating.value)}`
})

const tone = computed(() => {
  const rating = props.rating
  if (!rating) return 'neutral' as const
  const side = rating.value == null ? rating.side : rating.value <= -20 ? 'left' : rating.value >= 20 ? 'right' : 'centre'
  if (side === 'left') return 'info' as const
  if (side === 'right') return 'warning' as const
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
      :variant="editorial ? 'outline' : 'subtle'"
      :class="editorial ? '' : 'tabular-nums'"
    >
      {{ label }}
    </UBadge>
    <template #content>
      <div class="max-w-xs space-y-1 text-xs">
        <p v-if="editorial">
          {{ $t('outlet.ownJudgement') }}
        </p>
        <p v-else>
          {{ $t('outlet.accordingTo', { study: rating.citation.study, year: rating.citation.year }) }}
        </p>
        <p class="text-muted">
          {{ $t('outlet.measuredTitle', { title: rating.citation.measured_title }) }}
        </p>
        <p
          v-if="rating.citation.note"
          class="text-muted"
        >
          {{ rating.citation.note }}
        </p>
        <p
          v-else
          class="text-muted"
        >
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
