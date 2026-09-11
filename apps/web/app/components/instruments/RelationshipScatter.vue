<script setup lang="ts">
import type { PairRelationship } from '~/client'

/**
 * §3.4's figure: the measurement docs/ARCHITECTURE.md 4.4 describes in prose --
 * "cosine similarity cannot make the second decision at all: measured over
 * real clusters it scores genuine pairs 0.845 and junk pairs 0.843" -- drawn.
 *
 * X is cosine, Y is the reranker score, both already 0..1, so no domain
 * computation is needed the way the embedding scatter needs one. Ground truth
 * (`same_story`, the gate's own published decision) is fill versus hollow, the
 * one variable this figure exists to explain rather than a third measurement.
 * The two dashed lines are the site's *actual* thresholds
 * (`cluster_similarity_threshold`, `rerank_threshold`), not illustrative ones
 * -- moving either in `.env` moves these lines the next time this runs.
 */
const props = defineProps<{
  pairs?: readonly PairRelationship[] | null
  cosineThreshold?: number | null
  rerankerThreshold?: number | null
}>()

const { t } = useI18n()

const VIEW = 260
const PAD = 22

function toX(cosine: number): number {
  return PAD + Math.min(1, Math.max(0, cosine)) * (VIEW - 2 * PAD)
}
function toY(score: number): number {
  return VIEW - PAD - Math.min(1, Math.max(0, score)) * (VIEW - 2 * PAD)
}

const points = computed(() => (props.pairs ?? []).map(p => ({ ...p, x: toX(p.cosine), y: toY(p.reranker_score) })))
const cosineLineX = computed(() => (props.cosineThreshold != null ? toX(props.cosineThreshold) : null))
const rerankLineY = computed(() => (props.rerankerThreshold != null ? toY(props.rerankerThreshold) : null))

function label(pair: PairRelationship): string {
  const truth = pair.same_story ? t('paper.relationships.sameStory') : t('paper.relationships.differentStory')
  const lang = pair.cross_language ? t('paper.relationships.crossLanguage') : t('paper.relationships.sameLanguage')
  return `${t('paper.relationships.cosineLabel')} ${pair.cosine.toFixed(2)} · ${t('paper.relationships.rerankLabel')} ${pair.reranker_score.toFixed(2)} · ${truth} · ${lang}`
}
</script>

<template>
  <div class="space-y-2">
    <svg
      v-if="points.length"
      :viewBox="`0 0 ${VIEW} ${VIEW}`"
      role="img"
      :aria-label="t('paper.relationships.ariaLabel')"
      class="mx-auto block h-auto w-full max-w-[28rem]"
    >
      <line
        :x1="PAD"
        :y1="VIEW - PAD"
        :x2="VIEW - PAD"
        :y2="VIEW - PAD"
        stroke="var(--color-ink-700)"
        stroke-width="0.8"
      />
      <line
        :x1="PAD"
        :y1="PAD"
        :x2="PAD"
        :y2="VIEW - PAD"
        stroke="var(--color-ink-700)"
        stroke-width="0.8"
      />
      <text
        :x="VIEW / 2"
        :y="VIEW - 4"
        text-anchor="middle"
        font-size="8"
        fill="var(--ui-text-muted)"
      >{{ t('paper.relationships.xAxis') }}</text>
      <text
        :x="10"
        :y="VIEW / 2"
        text-anchor="middle"
        font-size="8"
        fill="var(--ui-text-muted)"
        :transform="`rotate(-90 10 ${VIEW / 2})`"
      >{{ t('paper.relationships.yAxis') }}</text>

      <line
        v-if="cosineLineX !== null"
        :x1="cosineLineX"
        :y1="PAD"
        :x2="cosineLineX"
        :y2="VIEW - PAD"
        stroke="var(--color-marker-ink)"
        stroke-width="0.8"
        stroke-dasharray="3 2"
      />
      <line
        v-if="rerankLineY !== null"
        :x1="PAD"
        :y1="rerankLineY"
        :x2="VIEW - PAD"
        :y2="rerankLineY"
        stroke="var(--color-marker-ink)"
        stroke-width="0.8"
        stroke-dasharray="3 2"
      />

      <g
        v-for="(pair, i) in points"
        :key="i"
      >
        <circle
          :cx="pair.x"
          :cy="pair.y"
          r="2.4"
          :fill="pair.same_story ? 'var(--color-ink-950)' : 'none'"
          stroke="var(--color-ink-700)"
          stroke-width="0.8"
          :fill-opacity="pair.same_story ? 0.75 : 1"
        />
        <title>{{ label(pair) }}</title>
      </g>
    </svg>
    <p
      v-else
      class="py-12 text-center text-sm text-muted"
    >
      {{ t('paper.stats.noSample') }}
    </p>
    <div
      v-if="points.length"
      class="flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted"
    >
      <span><span aria-hidden="true">●</span> {{ t('paper.relationships.legendFilled') }}</span>
      <span><span aria-hidden="true">○</span> {{ t('paper.relationships.legendHollow') }}</span>
      <span v-if="cosineLineX !== null || rerankLineY !== null">{{ t('paper.relationships.legendDashed') }}</span>
    </div>
  </div>
</template>
