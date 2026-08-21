<script setup lang="ts">
import type { OutletRead, SynthesisRead } from '~/client'

/**
 * How each newsroom framed the story — in three columns, two different ways.
 *
 * Seven paragraphs in a row read like an article about the news, which is the
 * one thing this page must not be. Three columns answer the question a reader
 * actually arrives with in one glance: "Nach Position" asks whether the
 * framing splits along political lines; "Nach Sprachregion" asks whether it
 * splits along the language border, which is the dimension no competitor
 * offers at all (CLAUDE.md 1.1). Both views show the same paragraphs — only
 * the grouping changes — so switching between them costs nothing to trust.
 *
 * Groups are a filter, never a verdict: a column's label is either the fög
 * bucket with its citation two clicks away, or a language, and "no fög
 * rating" / "no coverage" are stated rather than hidden.
 */
const props = defineProps<{
  synthesis: SynthesisRead
  outlets: OutletRead[]
}>()

const bySlug = computed(() =>
  Object.fromEntries((props.outlets ?? []).map(outlet => [outlet.slug, outlet]))
)

/**
 * Claims worth showing under a perspective: the ones that distinguish this
 * newsroom from the others. A claim every covering newsroom made is a shared
 * fact, and the overview already says it — repeating it under all seven
 * perspectives said nothing about framing, which is the only thing this
 * section is for.
 */
const distinctive = computed(() => {
  const covering = props.synthesis.perspectives?.length ?? 0
  if (covering < 2) return []
  return (props.synthesis.claims ?? []).filter((claim) => {
    const backing = (claim.outlet_slugs ?? []).length
    return backing > 0 && backing < covering
  })
})

function claimsFor(slug: string) {
  return distinctive.value.filter(c => (c.outlet_slugs ?? []).includes(slug))
}

const view = ref<'position' | 'region'>('position')

const POSITION_ORDER = ['left', 'centre', 'right'] as const
const positionColumns = computed(() =>
  POSITION_ORDER.map(key => ({
    key,
    perspectives: (props.synthesis.perspectives ?? []).filter(
      p => (bySlug.value[p.outlet_slug]?.lean ?? null) === key
    )
  }))
)
const unrated = computed(() =>
  (props.synthesis.perspectives ?? []).filter(p => !bySlug.value[p.outlet_slug]?.lean)
)

const REGION_ORDER = ['de', 'fr', 'it'] as const
const regionColumns = computed(() =>
  REGION_ORDER.map(key => ({
    key,
    perspectives: (props.synthesis.perspectives ?? []).filter(
      p => bySlug.value[p.outlet_slug]?.language === key
    )
  }))
)

const POSITION_TONE: Record<string, string> = {
  left: 'var(--color-lean-left)',
  centre: 'var(--color-lean-centre)',
  right: 'var(--color-lean-right)'
}
const REGION_TONE: Record<string, string> = {
  de: 'var(--color-pine-600)',
  fr: 'var(--color-pine-600)',
  it: 'var(--color-pine-600)'
}
</script>

<template>
  <div class="space-y-4">
    <!-- A lens, not a filter that hides anything: both views show every
         perspective the story has. -->
    <div
      class="inline-flex gap-1 rounded-full border border-default p-0.5"
      role="tablist"
    >
      <button
        v-for="option in (['position', 'region'] as const)"
        :key="option"
        type="button"
        role="tab"
        :aria-selected="view === option"
        class="rounded-full px-3 py-1 text-xs font-medium transition-colors"
        :class="view === option
          ? 'bg-[var(--color-pine-900)] text-white'
          : 'text-muted hover:text-default'"
        @click="view = option"
      >
        {{ $t(`story.view${option === 'position' ? 'Position' : 'Region'}`) }}
      </button>
    </div>

    <div
      v-if="view === 'position'"
      class="grid gap-3 md:grid-cols-3"
    >
      <div
        v-for="column in positionColumns"
        :key="column.key"
        class="space-y-2"
      >
        <div
          class="flex items-center gap-1.5 border-b-2 pb-1.5"
          :style="{ borderColor: POSITION_TONE[column.key] }"
        >
          <span class="text-sm font-semibold">{{ $t(`coverage.${column.key}`) }}</span>
          <span class="tabular-nums text-xs text-muted">{{ column.perspectives.length }}</span>
        </div>
        <PerspectiveCard
          v-for="perspective in column.perspectives"
          :key="perspective.outlet_slug"
          :perspective="perspective"
          :outlet="bySlug[perspective.outlet_slug]"
          :claims="claimsFor(perspective.outlet_slug)"
          :outlets="outlets"
        />
        <p
          v-if="!column.perspectives.length"
          class="rounded-lg border border-dashed border-default p-3 text-xs text-muted"
        >
          {{ $t('story.noPerspectiveHere') }}
        </p>
      </div>
    </div>

    <!-- Unrated outlets get their own strip rather than a column, so the three
         columns keep meaning "left / centre / right" — but they are shown,
         never folded into the middle, which would invent a position fög never
         measured. -->
    <div
      v-if="view === 'position' && unrated.length"
      class="space-y-2 rounded-lg border border-dashed border-default p-3"
    >
      <p class="eyebrow">
        {{ $t('coverage.unrated') }}
      </p>
      <div class="grid gap-3 md:grid-cols-3">
        <PerspectiveCard
          v-for="perspective in unrated"
          :key="perspective.outlet_slug"
          :perspective="perspective"
          :outlet="bySlug[perspective.outlet_slug]"
          :claims="claimsFor(perspective.outlet_slug)"
          :outlets="outlets"
        />
      </div>
    </div>

    <div
      v-if="view === 'region'"
      class="grid gap-3 md:grid-cols-3"
    >
      <div
        v-for="column in regionColumns"
        :key="column.key"
        class="space-y-2"
      >
        <div
          class="flex items-center gap-1.5 border-b-2 pb-1.5"
          :style="{ borderColor: REGION_TONE[column.key] }"
        >
          <span class="text-sm font-semibold">{{ $t('coverage.region_' + column.key) }}</span>
          <span class="tabular-nums text-xs text-muted">{{ column.perspectives.length }}</span>
        </div>
        <PerspectiveCard
          v-for="perspective in column.perspectives"
          :key="perspective.outlet_slug"
          :perspective="perspective"
          :outlet="bySlug[perspective.outlet_slug]"
          :claims="claimsFor(perspective.outlet_slug)"
          :outlets="outlets"
        />
        <!-- A silent region is exactly the fact this product exists to
             surface (CLAUDE.md 1.2), so it is stated, not left blank. -->
        <p
          v-if="!column.perspectives.length"
          class="rounded-lg border border-dashed border-default p-3 text-xs text-muted"
        >
          {{ $t('story.noCoverageHere') }}
        </p>
      </div>
    </div>

    <p class="border-l-2 border-default pl-3 text-xs text-muted">
      {{ $t('story.noVerdict') }}
    </p>
  </div>
</template>
