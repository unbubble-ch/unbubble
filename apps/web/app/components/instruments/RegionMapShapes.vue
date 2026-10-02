<script setup lang="ts">
import { LANGUAGES } from '#shared/domain/locales'
import regions from '~/assets/geo/language-regions.json'

/**
 * The geometry every `RegionMap` on the page draws, written into the document
 * once. Each map is then four `<use>` references to these paths, carrying only
 * its own fills.
 *
 * Inline, the shapes are about 11 KB per map, and the front page draws 34
 * maps: 410 of the 607 KB of `/de` on 2026-10-02 were the same four paths
 * repeated. Referenced, `/de` is 228 KB, 9 KB less under gzip, and HTML
 * parsing takes about 30% less time. Under zstd the repeats had already
 * compressed away, and Chromium spends a little more on layout for `<use>`,
 * so main-thread time is about even
 * (docs/evaluations/2026-10-02-mobile-page-speed.md).
 *
 * Pages without a map carry the shapes too, about 3 KB compressed. That is
 * the price of not having every page that draws a map remember to define
 * them: a page that forgot would show blank maps and nothing else.
 *
 * Mounted once in `app.vue`, so any page that renders a map has the shapes.
 * Hidden by size rather than `display: none`, which in some engines also
 * hides what a `<use>` references. The ids come from `regionShapeId`, the
 * one place both sides read them from.
 *
 * Only what every map shares is set here: the fill rule, the stroke join and
 * `non-scaling-stroke`. Fill and stroke stay unset so each `<use>` supplies
 * its own, which the referenced path inherits.
 */
const shape = regions.paths as Record<string, string>
const shapes = ['country', ...LANGUAGES].map(code => ({ id: regionShapeId(code), d: shape[code] ?? '' }))
</script>

<template>
  <svg
    aria-hidden="true"
    focusable="false"
    width="0"
    height="0"
    class="pointer-events-none absolute size-0 overflow-hidden"
  >
    <defs>
      <path
        v-for="item in shapes"
        :id="item.id"
        :key="item.id"
        :d="item.d"
        fill-rule="evenodd"
        stroke-linejoin="round"
        vector-effect="non-scaling-stroke"
      />
    </defs>
  </svg>
</template>
