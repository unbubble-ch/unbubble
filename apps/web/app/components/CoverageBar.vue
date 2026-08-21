<script setup lang="ts">
import type { Coverage } from '~/client'

/**
 * A story's coverage as a stacked bar: who reported it, by measured political
 * position, plus the share of newsrooms the study never measured.
 *
 * This is unbubble's substitute for a press photograph. It carries information
 * a newspaper front page cannot, and unlike a photo it is derived entirely from
 * cited data.
 *
 * The unrated segment is shown, never normalised away. fög measured no
 * Italian-language title and did not measure Watson under that name, so a story
 * can be well covered and still be largely unmeasured — hiding that would turn
 * an honest gap into an implied claim.
 */
const props = defineProps<{
  // Optional because the generated type marks it so: the field carries a
  // server-side default, which OpenAPI reports as not-required.
  coverage?: Coverage
  /** Compact hides the labels, for dense card grids. */
  compact?: boolean
}>()

const segments = computed(() => {
  const c = props.coverage
  if (!c) return []
  return [
    { key: 'left', n: c.left?.newsrooms ?? 0, outlets: c.left?.outlets ?? [], class: 'bg-[var(--color-lean-left)]' },
    { key: 'centre', n: c.centre?.newsrooms ?? 0, outlets: c.centre?.outlets ?? [], class: 'bg-[var(--color-lean-centre)]' },
    { key: 'right', n: c.right?.newsrooms ?? 0, outlets: c.right?.outlets ?? [], class: 'bg-[var(--color-lean-right)]' },
    { key: 'unrated', n: c.unrated?.newsrooms ?? 0, outlets: c.unrated?.outlets ?? [], class: 'bg-elevated border border-default' }
  ].filter(segment => segment.n > 0)
})

const total = computed(() => segments.value.reduce((sum, s) => sum + s.n, 0))
const rated = computed(() =>
  (props.coverage?.left?.newsrooms ?? 0)
  + (props.coverage?.centre?.newsrooms ?? 0)
  + (props.coverage?.right?.newsrooms ?? 0)
)
</script>

<template>
  <div
    v-if="total"
    class="space-y-1.5"
  >
    <div class="flex h-1.5 w-full overflow-hidden rounded-full">
      <UTooltip
        v-for="segment in segments"
        :key="segment.key"
        :text="`${$t('coverage.' + segment.key)}: ${segment.outlets.join(', ')}`"
      >
        <div
          :class="segment.class"
          class="h-full"
          :style="{ width: `${(segment.n / total) * 100}%`, minWidth: '6px' }"
        />
      </UTooltip>
    </div>

    <p
      v-if="!compact"
      class="text-xs text-muted"
    >
      <!-- Always says how many newsrooms the political split actually rests
           on, rather than implying the whole picture is measured. -->
      {{ $t('coverage.summary', { rated, total }) }}
    </p>
  </div>
</template>
