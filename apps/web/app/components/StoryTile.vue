<script setup lang="ts">
import type { StorySummary } from '~/client'

/**
 * One story on the front page: a headline in the serif, a line of measured
 * facts above it, and the two instruments beneath -- the Spectrum and the
 * language trio -- always in that order and at that height, so a reader's
 * eye learns where to look.
 *
 * No badges. Every badge this tile used to carry ("Für Linksleser",
 * "Umstritten", "Alle drei Sprachen") repeated either the section it sat in or
 * the instruments beneath it. The kicker states facts a badge could not: how
 * many newsrooms, and where they lie apart, or -- for a story only one newsroom
 * carried -- which one, and where fög put it.
 *
 * Images only where the section asks for them (`image`). Preview images are
 * publishers' assets at publishers' quality; in a list they take the eye from
 * the headline, and one in three is our own placeholder anyway.
 */
const props = defineProps<{
  story: StorySummary
  /** 'card' is a grid tile, 'row' a one-line list entry with the instruments on the right. */
  variant?: 'card' | 'row'
  /** Show the publisher's preview image (lead and broad-coverage tiles only). */
  image?: boolean
  /** 'lg' is a feature lead (bigger headline, longer summary); 'compact' a dense list row. */
  size?: 'md' | 'lg' | 'compact'
  /** Row variant: instruments beneath the text, whatever the width. */
  stacked?: boolean
  /**
   * How many lines the abstract may run. The default of two suits a list; a
   * tile sharing a column with a tall neighbour (the feature split's side
   * stories) gets a larger budget from its parent, so the text runs on until
   * the available height stops it instead of stopping mid-sentence above a
   * blank. Static class names, because Tailwind only ships what it can see.
   */
  summaryLines?: 2 | 3 | 4 | 6
  /**
   * Drop the per-story Swiss map. For tiles inside a section that already
   * states the language dimension in its own head (the Sprachgrenzen
   * columns, the trilingual block), a second map per story repeats the
   * heading in miniature.
   */
  noMap?: boolean
}>()

const CLAMP: Record<number, string> = {
  2: 'line-clamp-2',
  3: 'line-clamp-3',
  4: 'line-clamp-4',
  6: 'line-clamp-6'
}

const localePath = useLocalePath()
const variant = computed(() => props.variant ?? 'card')
const size = computed(() => props.size ?? 'md')
const to = computed(() => localePath(`/story/${props.story.slug}`))
const rowClamp = computed(() =>
  CLAMP[props.summaryLines ?? (size.value === 'lg' ? 3 : 2)]!
)

const { t, locale } = useI18n()
const age = computed(() => relativeAge(props.story.first_published_at, locale.value))
const { isStorySeen } = useReadMarks()
const seen = computed(() => isStorySeen(props.story.slug))

/**
 * The measured facts, as one line. A single-newsroom story names the newsroom
 * and its position -- that *is* the story on a page about who else did not
 * report it. Everything else says how many newsrooms, and the spread when the
 * server flagged it as contested.
 */
const kicker = computed(() => {
  const story = props.story
  const parts: string[] = []
  const single = story.newsroom_count === 1 ? spectrumModel(story.outlets) : null
  if (single) {
    const point = single.bins[0]?.points[0] ?? single.editorial.left[0] ?? single.editorial.right[0] ?? single.editorial.centre[0] ?? single.unmeasured[0]
    if (point) {
      parts.push(point.name)
      if (point.value != null) parts.push(formatLean(point.value))
      else if (point.side) parts.push(`${t(`coverage.${point.side}`)} · ${t('spectrum.editorial')}`)
    }
  } else {
    parts.push(t('story.newsroomCount', { n: story.newsroom_count }, story.newsroom_count))
    const spread = story.coverage?.lean_spread
    if ((story.coverage?.flags ?? []).includes('contested') && spread != null) {
      parts.push(t('story.spreadShort', { n: Math.round(spread) }))
    }
  }
  return parts.join(' · ')
})
</script>

<template>
  <!-- Two columns only when the row itself is wide enough: in a three-column
       block the same row stacks, headline above the instruments. Decided by
       the container, not the viewport, because the same component sits in
       both a full-width list and a narrow column on one page. -->
  <article
    v-if="variant === 'row'"
    class="@container"
  >
    <div
      class="grid grid-cols-1 items-center gap-4"
      :class="size === 'compact' || stacked ? '' : '@lg:grid-cols-[minmax(0,1fr)_minmax(180px,240px)] @lg:gap-8'"
    >
      <div class="min-w-0">
        <div class="flex items-baseline justify-between gap-3 text-[11px] text-muted">
          <span class="truncate">{{ kicker }}</span>
          <span
            v-if="age"
            class="shrink-0 tabular-nums"
          >{{ age }}</span>
        </div>
        <NuxtLink
          :to="to"
          class="group mt-1.5 block"
        >
          <h3
            class="headline transition-colors group-hover:text-ink-600"
            :class="[size === 'compact' ? 'text-[16px]' : size === 'lg' ? 'text-[22px]' : 'text-[18px]', seen ? 'text-muted' : '']"
          >
            {{ story.title }}
          </h3>
          <!-- The abstract is not optional decoration: a title-only row reads
               as an index entry, and the reader has read none of the articles
               this story compares. Clamped, never absent where one exists. -->
          <p
            v-if="story.summary"
            class="mt-2 text-[14px] leading-normal text-muted"
            :class="rowClamp"
          >
            {{ story.summary }}
          </p>
        </NuxtLink>
      </div>
      <div class="flex items-center gap-3">
        <LeanDots
          class="min-w-0 flex-1"
          :outlets="story.outlets"
          :flags="story.coverage?.flags"
          size="sm"
        />
        <RegionMap
          v-if="!noMap"
          :by-language="story.coverage?.by_language"
          :tracked="story.coverage?.newsrooms_tracked"
          :size="40"
          compact
        />
      </div>
    </div>
  </article>

  <article
    v-else
    class="flex h-full flex-col gap-3.5"
  >
    <NuxtLink
      v-if="image"
      :to="to"
      class="block"
    >
      <PreviewImage
        :src="story.preview_image_url"
        :alt="story.title"
        :ratio="size === 'lg' ? 'banner' : 'wide'"
        rounded="rounded-none"
        class="duotone"
      />
    </NuxtLink>

    <div class="flex items-baseline justify-between gap-3 text-[11px] text-muted">
      <span class="truncate">{{ kicker }}</span>
      <span
        v-if="age"
        class="shrink-0 tabular-nums"
      >{{ age }}</span>
    </div>

    <NuxtLink
      :to="to"
      class="group block"
    >
      <h3
        class="headline transition-colors group-hover:text-ink-600"
        :class="[size === 'lg' ? 'text-[26px] sm:text-[30px]' : 'text-[20px] line-clamp-3', seen ? 'text-muted' : '']"
      >
        {{ story.title }}
      </h3>
    </NuxtLink>

    <p
      v-if="story.summary"
      class="leading-normal text-muted"
      :class="size === 'lg' ? 'prose-serif text-[16px] text-default line-clamp-3' : 'text-[14px] line-clamp-3'"
    >
      {{ story.summary }}
    </p>

    <div class="mt-auto flex items-center gap-3 pt-2">
      <LeanDots
        class="min-w-0 flex-1"
        :outlets="story.outlets"
        :flags="story.coverage?.flags"
        size="sm"
      />
      <RegionMap
        :by-language="story.coverage?.by_language"
        :tracked="story.coverage?.newsrooms_tracked"
        :size="40"
        compact
      />
    </div>
  </article>
</template>
