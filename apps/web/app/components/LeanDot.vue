<script setup lang="ts">
import type { OutletRead } from '~/client'

/**
 * The compact form of a lean badge: a coloured dot and a word.
 *
 * Same rule as the full badge — unbubble never says an outlet is left or right
 * in its own voice, so the tooltip names the study (CLAUDE.md 1.3). An outlet
 * fög never measured says so rather than being quietly dropped into the middle.
 */
const props = defineProps<{ lean: OutletRead['lean'] }>()

const COLOURS: Record<string, string> = {
  left: 'var(--color-lean-left)',
  centre: 'var(--color-lean-centre)',
  right: 'var(--color-lean-right)'
}

const colour = computed(() => (props.lean ? COLOURS[props.lean] : 'transparent'))
</script>

<template>
  <UTooltip
    :text="lean ? $t('coverage.leanSource') : $t('outlet.noRatingHint')"
    :delay-duration="150"
  >
    <span class="inline-flex items-center gap-1.5 whitespace-nowrap">
      <span
        class="size-2 rounded-full ring-1 ring-inset ring-black/10"
        :style="{ backgroundColor: colour }"
        aria-hidden="true"
      />
      <span class="font-medium">
        {{ lean ? $t(`coverage.${lean}`) : $t('outlet.noRating') }}
      </span>
    </span>
  </UTooltip>
</template>
