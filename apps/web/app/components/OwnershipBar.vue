<script setup lang="ts">
/**
 * Who holds what, as a bar.
 *
 * "Die Familie Ringier hält zusammen mit CEO Marc Walder 75 Prozent der Aktien,
 * die Versicherungsgruppe Die Mobiliar seit 2020 die übrigen 25 Prozent" is
 * accurate and nobody reads it. The same fact as a proportioned bar is
 * understood before the sentence beneath it has been started.
 *
 * A holder with no published percentage still appears, in a hatched remainder
 * segment rather than silently dropped or given an invented share — Swiss AGs
 * are not obliged to publish a share register, so "not disclosed" is the
 * commonest honest answer and the chart has to be able to say it.
 */
const props = defineProps<{
  holders: { name?: string, percent?: number, note?: string }[]
}>()

/** Deterministic tints, darkest for the largest holder. */
const TINTS = [
  'var(--color-pine-700)',
  'var(--color-pine-500)',
  'var(--color-pine-300)',
  'var(--color-pine-200)'
]

const known = computed(() =>
  props.holders
    .filter(h => typeof h.percent === 'number')
    .sort((a, b) => (b.percent ?? 0) - (a.percent ?? 0))
)
const unknown = computed(() => props.holders.filter(h => typeof h.percent !== 'number'))
const accounted = computed(() => known.value.reduce((n, h) => n + (h.percent ?? 0), 0))

/**
 * What nobody published, rounded to the precision the disclosures use.
 *
 * Rounded rather than raw because subtracting notified stakes from 100 in binary
 * floating point produced "10.797000000000011% nicht offengelegt" -- three
 * decimals of real disclosure followed by twelve digits of arithmetic noise,
 * which reads as a data-quality problem in a section whose whole job is to look
 * trustworthy. Three decimals is what SIX notifications carry (75.973%), so
 * nothing real is lost.
 */
const remainder = computed(() =>
  Math.max(0, Math.round((100 - accounted.value) * 1000) / 1000)
)
</script>

<template>
  <div class="space-y-3">
    <div class="flex h-7 w-full overflow-hidden rounded-lg ring-1 ring-inset ring-black/10">
      <div
        v-for="(holder, index) in known"
        :key="holder.name"
        class="flex items-center justify-center text-[11px] font-semibold text-white"
        :style="{ width: `${holder.percent}%`, backgroundColor: TINTS[index % TINTS.length] }"
        :title="`${holder.name}: ${holder.percent}%`"
      >
        <span v-if="(holder.percent ?? 0) >= 12">{{ holder.percent }}%</span>
      </div>
      <!-- Not-disclosed is drawn, not omitted: a bar that silently adds up to
           less than 100 reads as a rendering bug. -->
      <div
        v-if="remainder > 0"
        class="flex items-center justify-center bg-[repeating-linear-gradient(45deg,var(--color-hairline),var(--color-hairline)_4px,transparent_4px,transparent_8px)] text-[11px] text-muted"
        :style="{ width: `${remainder}%` }"
        :title="$t('ownership.undisclosed')"
      >
        <span v-if="remainder >= 12">{{ remainder }}%</span>
      </div>
    </div>

    <ul class="space-y-1.5 text-sm">
      <li
        v-for="(holder, index) in known"
        :key="holder.name"
        class="flex items-baseline gap-2"
      >
        <span
          class="mt-1 size-2.5 shrink-0 rounded-full"
          :style="{ backgroundColor: TINTS[index % TINTS.length] }"
        />
        <span class="font-medium">{{ holder.percent }}%</span>
        <span class="min-w-0">
          {{ holder.name }}
          <span
            v-if="holder.note"
            class="text-muted"
          >— {{ holder.note }}</span>
        </span>
      </li>
      <li
        v-for="holder in unknown"
        :key="holder.name"
        class="flex items-baseline gap-2 text-muted"
      >
        <span class="mt-1 size-2.5 shrink-0 rounded-full ring-1 ring-inset ring-[var(--color-hairline)]" />
        <span>{{ holder.name }} — {{ $t('ownership.undisclosed') }}</span>
      </li>
      <li
        v-if="remainder > 0 && !unknown.length"
        class="text-xs text-muted"
      >
        {{ $t('ownership.remainderUndisclosed', { percent: remainder }) }}
      </li>
    </ul>
  </div>
</template>
