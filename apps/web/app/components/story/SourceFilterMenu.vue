<script setup lang="ts">
import type { OwnershipType } from '~/client'

/**
 * "Which newspapers do I trust?", as a control.
 *
 * The premise of the publisher pages is that ownership is a fact a reader wants
 * to act on and not merely read: someone who does not want to weight a listed
 * company answering to a share price, or who wants the cooperative and
 * foundation-owned titles first, can say so once here and have every story page
 * honour it.
 *
 * What it deliberately does not do is remove anything. Filtered sources are
 * dimmed and sorted to the bottom of their column, and the menu says so in the
 * footer. A product built to get people out of their bubble cannot ship a
 * control that builds a tighter one, and the reader always keeps the evidence
 * that a source exists and what their own setting did to it.
 */
const { filters, active, reset: resetFilters, toggleOwnership: toggleOwnershipFilter } = useSourceFilters()

// Which filters readers actually use, counted by what was touched, not by the
// resulting set: the set is kept per browser and would count the same reader
// again on every story.
function toggleOwnership(type: OwnershipType) {
  toggleOwnershipFilter(type)
  track('source-filter', { action: 'ownership', value: type })
}
function reset() {
  resetFilters()
  track('source-filter', { action: 'reset' })
}
watch(() => filters.value.allowUnrated, (value) => {
  track('source-filter', { action: 'unrated', value: String(value) })
})

/**
 * Every bucket, in the order they appear on a publisher page. Listed statically
 * rather than derived from the outlets on screen: a menu whose options appear
 * and disappear per story is unusable, and the answer to "can I filter out
 * listed companies" must not depend on whether one covered today's news.
 */
const OWNERSHIP: OwnershipType[] = [
  'public_broadcaster',
  'listed_company',
  'private_company',
  'foundation',
  'cooperative'
]

/**
 * Thresholds as stars, not as raw numbers. Two studies on two scales back the
 * score, so a "70+" control would be meaningless for the one outlet measured
 * out of 10 -- these are shares of whichever scale measured the title, which is
 * exactly what the stars beside each card already show.
 */
const QUALITY_STEPS = [
  { label: '3+', value: 0.5 },
  { label: '4+', value: 0.7 },
  { label: '4.5+', value: 0.85 }
]

const open = ref(false)

const count = computed(() =>
  filters.value.ownership.length
  + (filters.value.minQuality === null ? 0 : 1)
  + (filters.value.allowUnrated ? 0 : 1)
)

function setQuality(value: number | null) {
  const next = filters.value.minQuality === value ? null : value
  filters.value = { ...filters.value, minQuality: next }
  track('source-filter', { action: 'quality', value: String(next) })
}
</script>

<template>
  <UPopover v-model:open="open">
    <UButton
      color="neutral"
      :variant="active ? 'solid' : 'outline'"
      size="xs"
      icon="i-lucide-sliders-horizontal"
    >
      {{ $t('filters.label') }}
      <UBadge
        v-if="count"
        color="neutral"
        variant="soft"
        size="sm"
        class="tabular-nums"
      >
        {{ count }}
      </UBadge>
    </UButton>

    <template #content>
      <div class="w-72 space-y-4 p-4 text-sm">
        <div class="space-y-2">
          <p class="eyebrow">
            {{ $t('filters.ownership') }}
          </p>
          <div class="flex flex-wrap gap-1.5">
            <button
              v-for="type in OWNERSHIP"
              :key="type"
              type="button"
              class="rounded-full border px-2.5 py-1 text-xs font-medium transition-colors"
              :class="filters.ownership.includes(type)
                ? 'border-ink-950 bg-ink-950 text-white'
                : 'border-default text-muted hover:text-default'"
              :aria-pressed="filters.ownership.includes(type)"
              @click="toggleOwnership(type)"
            >
              {{ $t(`ownership.${type}`) }}
            </button>
          </div>
        </div>

        <div class="space-y-2">
          <p class="eyebrow">
            {{ $t('filters.quality') }}
          </p>
          <div class="flex flex-wrap gap-1.5">
            <button
              v-for="step in QUALITY_STEPS"
              :key="step.label"
              type="button"
              class="rounded-full border px-2.5 py-1 text-xs font-medium tabular-nums transition-colors"
              :class="filters.minQuality === step.value
                ? 'border-ink-950 bg-ink-950 text-white'
                : 'border-default text-muted hover:text-default'"
              :aria-pressed="filters.minQuality === step.value"
              @click="setQuality(step.value)"
            >
              ★ {{ step.label }}
            </button>
          </div>
          <!-- Opt-in, and off by default on purpose: SRF, RTS and RSI carry no
               quality score, and quietly failing them on a threshold would sink
               the public broadcasters on a number nobody published about them
               (docs/product.md 1.3). -->
          <USwitch
            v-model="filters.allowUnrated"
            size="xs"
            :label="$t('filters.allowUnrated')"
          />
        </div>

        <div class="flex items-center justify-between gap-2 border-t border-default pt-3">
          <p class="text-xs text-muted">
            {{ $t('filters.neverHidden') }}
          </p>
          <UButton
            v-if="active"
            color="neutral"
            variant="ghost"
            size="xs"
            @click="reset()"
          >
            {{ $t('filters.reset') }}
          </UButton>
        </div>
      </div>
    </template>
  </UPopover>
</template>
