<script setup lang="ts">
import { spectrumModel, talliedNewsrooms, zoneOf } from '#shared/domain/spectrum'
import type { ResolvedCard } from '#shared/domain/story'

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
  story: ResolvedCard
  /** 'card' is a grid tile, 'row' a one-line list entry with the instruments on the right. */
  variant?: 'card' | 'row'
  /** Show the publisher's preview image (broad-coverage tiles and the latest list). */
  image?: boolean
  /** Picture proportion on a card; the latest pairs use the flat banner so two side by side stay low. */
  imageRatio?: 'wide' | 'banner'
  /**
   * Keep an empty frame when this story has no picture, because the tile
   * beside it in the same row does. Decided by the row, not by the tile:
   * a tile cannot see its neighbour.
   */
  imagePlaceholder?: boolean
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
  /**
   * The time of day the story began, printed in place of the age. A list that
   * is already one day long (the archive) has no use for «vor 3 Wochen» on
   * every row; when on that day each story began is what orders it, so it
   * stands in a column of its own, level with the middle of the row, where the
   * eye runs down it.
   */
  clock?: { label: string, datetime: string }
  /**
   * Leave the abstract out. Only for the archive, which is an index of a day
   * whose job is to send the reader on to the story page: sixty abstracts in
   * a row would make it a second front page.
   */
  noSummary?: boolean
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

/** A row shows its illustration only when one exists: no placeholder panel in a list. */
const rowImage = computed(() => Boolean(props.image && props.story.illustration_url))

const { t } = useI18n()
const age = useStoryAge(() => props.story)
const { isStorySeen } = useReadMarks()
const seen = computed(() => isStorySeen(props.story.slug))

/**
 * The measured facts, as one line. A single-newsroom story names the newsroom
 * and its side -- that *is* the story on a page about who else did not report
 * it. Everything else says how many newsrooms, counted the way the tally
 * beneath draws them, so the number and the dots always agree (owner,
 * 2026-09-07: "8 Redaktionen" over nine dots read as a page that cannot
 * count). No article count and no spread here: both repeated what the story
 * page states, and neither was legible without the story page's context.
 */
const kicker = computed(() => {
  const story = props.story
  const model = spectrumModel(story.outlets)
  const count = talliedNewsrooms(story.outlets) || story.newsroom_count
  if (count === 1) {
    const point = model.bins[0]?.points[0] ?? model.editorial.left[0] ?? model.editorial.right[0] ?? model.editorial.centre[0] ?? model.unmeasured[0]
    if (point) {
      const side = point.value != null || point.side ? t(`coverage.${zoneOf(point, model)}`) : t('spectrum.unmeasured')
      return `${point.name} · ${side}`
    }
  }
  return t('story.newsroomCount', { n: count }, count)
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
    <!-- With a picture, the row is text left and picture right, instruments
         under the text; without one, the instruments take the right column
         as before (or sit beneath, when stacked). -->
    <div
      class="grid grid-cols-1 items-center gap-4"
      :class="rowImage
        ? '@lg:grid-cols-[minmax(0,1fr)_340px] @lg:gap-10'
        : clock
          ? 'grid-cols-[minmax(0,1fr)_auto] @lg:grid-cols-[minmax(0,1fr)_auto_minmax(180px,240px)] @lg:gap-8'
          : size === 'compact' || stacked ? '' : '@lg:grid-cols-[minmax(0,1fr)_minmax(180px,240px)] @lg:gap-8'"
    >
      <PreviewImage
        v-if="rowImage"
        :src="story.illustration_url"
        :placeholder="imagePlaceholder"
        :to="to"
        :alt="story.title"
        ratio="wide"
        rounded="rounded-none"
        class="@lg:order-2"
      />
      <div class="min-w-0">
        <div class="flex items-baseline justify-between gap-3 text-micro text-muted">
          <span class="truncate">{{ kicker }}<CommentaryCount :story="story" /></span>
          <span
            v-if="age && !clock"
            class="shrink-0 tabular-nums"
          >{{ age }}</span>
        </div>
        <NuxtLink
          :to="to"
          class="group mt-1.5 block"
        >
          <h3
            class="headline transition-colors group-hover:text-ink-600"
            :class="[size === 'compact' ? 'text-read' : size === 'lg' ? 'text-feature' : 'text-lede', seen ? 'text-muted' : '']"
          >
            {{ story.title }}
          </h3>
          <!-- The abstract is not optional decoration: a title-only row reads
               as an index entry, and the reader has read none of the articles
               this story compares. Clamped, never absent where one exists. -->
          <p
            v-if="story.summary && !noSummary"
            class="mt-2 text-note leading-normal text-muted"
            :class="rowClamp"
          >
            {{ story.summary }}
          </p>
        </NuxtLink>
        <div
          v-if="rowImage"
          class="mt-4 flex items-center gap-3"
        >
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
      <!-- A column of its own, so the grid centres it against the whole row
           and not against the kicker line. No `tabular-nums`: Schibsted
           Grotesk widens the colon under it, and «00 : 02» reads as a score. -->
      <time
        v-if="clock && !rowImage"
        class="shrink-0 whitespace-nowrap text-note text-muted"
        :datetime="clock.datetime"
      >{{ clock.label }}</time>
      <div
        v-if="!rowImage"
        class="flex items-center gap-3"
        :class="clock ? 'col-span-2 @lg:col-span-1' : ''"
      >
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
    <PreviewImage
      v-if="image"
      :src="story.illustration_url"
      :placeholder="imagePlaceholder"
      :to="to"
      :alt="story.title"
      :ratio="imageRatio ?? (size === 'lg' ? 'banner' : 'wide')"
      rounded="rounded-none"
    />

    <div class="flex items-baseline justify-between gap-3 text-micro text-muted">
      <span class="truncate">{{ kicker }}<CommentaryCount :story="story" /></span>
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
        :class="[size === 'lg' ? 'text-[26px] sm:text-[30px]' : 'text-feature line-clamp-3', seen ? 'text-muted' : '']"
      >
        {{ story.title }}
      </h3>
    </NuxtLink>

    <p
      v-if="story.summary"
      class="leading-normal text-muted"
      :class="size === 'lg' ? 'prose-serif text-read text-default line-clamp-3' : 'text-note line-clamp-3'"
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
