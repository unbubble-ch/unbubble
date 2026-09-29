<script setup lang="ts">
/**
 * A horizontal bar chart, drawn in CSS.
 *
 * No chart library: the site already draws every proportion this way -- the
 * coverage bar, the ownership split -- and a dependency that renders to canvas
 * would also put these numbers out of reach of a screen reader and of anyone
 * reading the page source to check them. On an audit page that matters more than
 * usual: the whole point is that the figures are checkable.
 */
const props = defineProps<{
  /**
   * `null` is a count withheld because it is small (the reader statistics hide
   * anything under ten): it draws no bar and prints `withheld` instead of a
   * number, so it can be neither read nor measured off the bar.
   */
  rows: { key: string, label: string, value: number | null, colour?: string, note?: string, to?: string }[]
  /** Scale against this rather than the largest row, when a total is meaningful. */
  total?: number
  /** Render each value as "n (x%)" of the total. */
  share?: boolean
  /** What a withheld row prints, e.g. "< 10". */
  withheld?: string
}>()

const scale = computed(() => {
  const largest = Math.max(0, ...props.rows.map(r => r.value ?? 0))
  return props.total && props.total > 0 ? props.total : largest || 1
})

function percent(value: number): number {
  return props.total && props.total > 0 ? Math.round((value / props.total) * 100) : 0
}
</script>

<template>
  <div class="space-y-1.5">
    <div
      v-for="row in rows"
      :key="row.key"
      class="grid grid-cols-[minmax(0,7rem)_1fr_auto] items-center gap-3 text-xs sm:grid-cols-[minmax(9rem,13rem)_1fr_auto]"
    >
      <span class="leading-tight text-muted">
        <NuxtLink
          v-if="row.to"
          :to="row.to"
          class="hover:text-default hover:underline"
        >{{ row.label }}</NuxtLink>
        <template v-else>{{ row.label }}</template>
        <span
          v-if="row.note"
          class="ml-1 text-micro tabular-nums opacity-70"
        >{{ row.note }}</span>
      </span>
      <span class="h-2.5 overflow-hidden rounded-full bg-hairline">
        <span
          class="block h-full rounded-full transition-[width]"
          :style="{
            width: `${row.value === null ? 0 : Math.max(row.value > 0 ? 2 : 0, (row.value / scale) * 100)}%`,
            background: row.colour ?? 'var(--color-ink-700)'
          }"
        />
      </span>
      <span
        v-if="row.value === null"
        class="tabular-nums whitespace-nowrap text-muted"
      >{{ withheld ?? '–' }}</span>
      <span
        v-else
        class="tabular-nums whitespace-nowrap"
      >
        {{ row.value }}<span
          v-if="share && total"
          class="ml-1 text-muted"
        >({{ percent(row.value) }}%)</span>
      </span>
    </div>
  </div>
</template>
