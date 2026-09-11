<script setup lang="ts">
import type { EmbeddingPoint } from '~/client'

/**
 * §3.3's figure: where a real week of articles sits in the embedding space,
 * projected to two dimensions. Plain inline SVG, no charting library
 * (2026-08-31, after weighing ApexCharts and choosing to stay in the house
 * style that every other figure on this site already uses) -- circles,
 * squares and triangles in one ink tone, exactly the "shape and position
 * carry meaning, hue never does" rule `LeanSpectrum` and `RegionMap` already
 * follow. Hue is reserved for the one marker accent (main.css); a third
 * categorical axis drawn in colour here would be the first break of that rule.
 *
 * Marker shape is the reader's language, filled versus hollow is whether the
 * article ended up in a published or candidate story -- the one honest
 * "clustered or not" fact this projection can show, since the real clustering
 * decision happens in the full-dimensional space with a reranker on top
 * (docs/ARCHITECTURE.md 4.4), not here.
 */
const props = defineProps<{
  points?: readonly EmbeddingPoint[] | null
}>()

const { t } = useI18n()

const VIEW_W = 420
const VIEW_H = 260
const PAD = 18

const projected = computed(() => {
  const pts = props.points ?? []
  if (!pts.length) return []
  const xs = pts.map(p => p.x)
  const ys = pts.map(p => p.y)
  const minX = Math.min(...xs)
  const maxX = Math.max(...xs)
  const minY = Math.min(...ys)
  const maxY = Math.max(...ys)
  const spanX = maxX - minX || 1
  const spanY = maxY - minY || 1
  return pts.map(p => ({
    ...p,
    // SVG y grows downward; data y has no inherent direction, but flipping it
    // keeps the convention readers expect from every other chart they have seen.
    cx: PAD + ((p.x - minX) / spanX) * (VIEW_W - 2 * PAD),
    cy: VIEW_H - PAD - ((p.y - minY) / spanY) * (VIEW_H - 2 * PAD)
  }))
})

function label(point: EmbeddingPoint): string {
  const clustered = point.story_slug ? t('paper.embedding.clustered') : t('paper.embedding.standalone')
  return `${point.title} — ${point.outlet_slug} — ${clustered}`
}
</script>

<template>
  <div class="space-y-2">
    <svg
      v-if="projected.length"
      :viewBox="`0 0 ${VIEW_W} ${VIEW_H}`"
      role="img"
      :aria-label="t('paper.embedding.ariaLabel')"
      class="w-full"
      style="max-height: 22rem;"
    >
      <rect
        :width="VIEW_W"
        :height="VIEW_H"
        fill="none"
      />
      <g
        v-for="point in projected"
        :key="point.title + point.cx + point.cy"
      >
        <circle
          v-if="point.language === 'de'"
          :cx="point.cx"
          :cy="point.cy"
          r="2.6"
          :fill="point.story_slug ? 'var(--color-ink-950)' : 'none'"
          :stroke="'var(--color-ink-700)'"
          stroke-width="0.8"
          :fill-opacity="point.story_slug ? 0.85 : 1"
        />
        <rect
          v-else-if="point.language === 'fr'"
          :x="point.cx - 2.3"
          :y="point.cy - 2.3"
          width="4.6"
          height="4.6"
          :fill="point.story_slug ? 'var(--color-ink-950)' : 'none'"
          :stroke="'var(--color-ink-700)'"
          stroke-width="0.8"
        />
        <polygon
          v-else
          :points="`${point.cx},${point.cy - 3.1} ${point.cx - 2.8},${point.cy + 2.2} ${point.cx + 2.8},${point.cy + 2.2}`"
          :fill="point.story_slug ? 'var(--color-ink-950)' : 'none'"
          :stroke="'var(--color-ink-700)'"
          stroke-width="0.8"
        />
        <title>{{ label(point) }}</title>
      </g>
    </svg>
    <p
      v-else
      class="py-12 text-center text-sm text-muted"
    >
      {{ t('paper.stats.noSample') }}
    </p>
    <div
      v-if="projected.length"
      class="flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted"
    >
      <span><span aria-hidden="true">●</span> {{ t('paper.embedding.legendDe') }}</span>
      <span><span aria-hidden="true">■</span> {{ t('paper.embedding.legendFr') }}</span>
      <span><span aria-hidden="true">▲</span> {{ t('paper.embedding.legendIt') }}</span>
      <span>{{ t('paper.embedding.legendFill') }}</span>
    </div>
  </div>
</template>
