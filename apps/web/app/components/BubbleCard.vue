<script setup lang="ts">
import type { OutletRead, StorySource, SynthesisClaim, SynthesisRead } from '~/client'

/**
 * One article, one card: the newsroom's own reporting and unbubble's reading
 * of it, together.
 *
 * These used to be two tabs -- Perspektiven (unbubble's framing paragraphs)
 * and Originalartikel (the source list) -- and a reader had to hold one in
 * mind while checking the other to see whether a framing matched its source.
 * Married into one card, "what the newsroom wrote" and "how unbubble reads it"
 * sit side by side for the same outlet, which is what a reader actually wants
 * to compare.
 *
 * The two are still visually separated, not blended: the headline and gist
 * are the newsroom's own words, hotlinked out to them; "Unsere Einordnung" is
 * unbubble's own paraphrase, and keeping a label on it is the same rule that
 * keeps a claim out of quotation marks (CLAUDE.md 1.3, 7.3) -- attribution
 * must survive a redesign, not just a guardrail.
 */
const props = defineProps<{
  source: StorySource
  /** The one article this card shows. A newsroom that covered the story twice
      gets two cards -- the second piece is genuinely more reporting, and
      hiding it under a "more from this newsroom" line made it look like a
      footnote to the first. Syndicated copies are the opposite case and stay
      collapsed below: same text, another masthead, no additional reporting. */
  article: NonNullable<StorySource['article']>
  /** Absent when this outlet's article never got a Stage 1 extraction, or no
      synthesis exists yet for the story at all. */
  perspective?: NonNullable<SynthesisRead['perspectives']>[number]
  claims: SynthesisClaim[]
  outlets: OutletRead[]
  /** Published before every other member of this story. */
  first?: boolean
  /** A piece about the story's subject that is not a report of its event.
   *
   * Marked so the reader can tell that this choice is less about getting
   * informed and more about getting a perspective on the wider subject
   * (CLAUDE.md 1.4). It carries no "Unsere Einordnung" and no claim chips,
   * because the synthesis describes the coverage and this is not part of it. */
  commentary?: boolean
}>()

const { locale } = useI18n()
const localePath = useLocalePath()

const article = computed(() => props.article)
const age = computed(() => relativeAge(article.value.published_at, locale.value))
// Syndicated copies belong to the group, not to each of its articles, so they
// are named once -- on the card for the article they are actually copies of.
/** The fög Jahrbuch quality score, absent for the three broadcasters. */
const qualityRating = computed(
  () => props.source.outlet.ratings?.find(r => r.dimension === 'quality') ?? null
)

const copies = computed(() =>
  props.article.id === props.source.article?.id ? props.source.syndicated_copies ?? [] : []
)

/** Same newsroom, same text, new headline. Carried by the article it duplicates,
 *  so a newsroom that re-ran two of its pieces does not put both alternate
 *  headlines under whichever card came first. */
const reruns = computed(() => props.article.republished_as ?? [])

const bySlug = computed(() =>
  Object.fromEntries((props.outlets ?? []).map(o => [o.slug, o]))
)
const nameOf = (slug: string) => bySlug.value[slug]?.name ?? slug
</script>

<template>
  <!-- A full border and its own surface, not just a hairline: stacked in a
       column, adjacent cards with only a top rule blurred into one long
       block and it was unclear where one article ended and the next began. -->
  <article
    class="space-y-2 rounded-xl border border-default bg-[var(--color-surface)] p-4 shadow-sm"
  >
    <!-- One line, never wrapping: the outlet and owner truncate and the age
         holds the right edge. Allowed to wrap, "Corriere del Ticino" plus
         "Fondazione Corriere del Ticino" pushed the age onto a second row
         while "Blick / Ringier AG" did not, so every card in a column started
         its headline at a different height and the grid looked broken. Fixed
         geometry per card is worth more here than showing a long owner name in
         full -- the outlet profile has room for that.
         No fög number either: "-9" or "+59" means nothing without the
         methodology, and the column heading already says Links, Mitte or
         Rechts (CLAUDE.md 8.3). -->
    <div class="space-y-0.5 text-xs">
      <div class="flex items-center gap-2">
        <OutletFavicon
          :src="source.outlet.favicon_url"
          :name="source.outlet.name"
        />
        <ULink
          :to="localePath(`/outlet/${source.outlet.slug}`)"
          class="min-w-0 flex-1 truncate font-semibold"
        >
          {{ source.outlet.name }}
        </ULink>
        <span
          v-if="age"
          class="shrink-0 whitespace-nowrap tabular-nums text-muted"
        >{{ age }}</span>
      </div>
      <div class="flex items-center gap-1.5 text-muted">
        <QualityStars :rating="qualityRating" />
        <span class="min-w-0 truncate">{{ source.newsroom.owner.name }}</span>
      </div>
    </div>

    <!-- The headline in the reader's language leads, with the newsroom's own
         wording underneath it.
         This used to show only the original, on the reasoning that seeing the
         actual French headline is part of breaking the bubble (CLAUDE.md 8.2).
         Half true: a reader who cannot read French learns nothing from it and
         stays in the bubble. Both, in this order, is what actually works --
         you understand what the newsroom said, and you can see that it said it
         in French. The original keeps its `lang` attribute so screen readers
         and hyphenation still treat it as the language it is. -->
    <a
      :href="article.url"
      target="_blank"
      rel="noopener"
      class="group block space-y-0.5"
    >
      <p
        class="font-medium leading-snug transition-colors group-hover:text-primary-700"
        :lang="article.title_translated ? locale : article.language"
      >
        {{ article.title_translated || article.title }}
        <UIcon
          name="i-lucide-external-link"
          class="ms-0.5 inline size-3.5 align-baseline text-muted"
        />
      </p>
      <p
        v-if="article.title_translated"
        class="text-xs leading-snug text-muted"
        :lang="article.language"
      >
        <span class="uppercase tracking-wide">{{ article.language }}</span>
        {{ article.title }}
      </p>
    </a>

    <!-- ...with a one-line abstract underneath in the reader's own language. -->
    <p
      v-if="article.gist"
      class="text-[13px] leading-snug text-muted"
    >
      {{ article.gist }}
    </p>

    <div class="flex flex-wrap items-center gap-1">
      <UBadge
        v-if="commentary"
        color="neutral"
        variant="subtle"
        size="sm"
        class="rounded-full"
      >
        {{ $t('story.commentary') }}
      </UBadge>
      <UBadge
        v-if="first"
        color="primary"
        variant="soft"
        size="sm"
        class="rounded-full"
      >
        {{ $t('story.firstToReport') }}
      </UBadge>
      <UBadge
        v-if="article.is_opinion"
        color="neutral"
        variant="outline"
        size="sm"
      >
        {{ $t('story.opinion') }}
      </UBadge>
      <UBadge
        v-if="article.paywalled"
        color="neutral"
        variant="soft"
        size="sm"
      >
        {{ $t('story.paywalled') }}
      </UBadge>
    </div>

    <!-- unbubble's own reading of this article -- clearly labelled, because
         this is the one paragraph on the card that is our paraphrase rather
         than the newsroom's words (CLAUDE.md 1.3). -->
    <div
      v-if="perspective"
      class="space-y-1.5 rounded-lg bg-[var(--color-pine-50)] p-2.5"
    >
      <p class="eyebrow">
        {{ $t('story.ourAssessment') }}
      </p>
      <p class="text-[13px] leading-relaxed">
        {{ perspective.text }}
      </p>
      <!-- Quotes stay in their original language on purpose. -->
      <blockquote
        v-if="perspective.quote"
        class="border-l-2 border-primary pl-2.5 text-xs italic text-muted"
      >
        {{ perspective.quote }}
      </blockquote>
      <!-- Which other newsrooms made the same claim: the set is smaller than
           "everyone", which is what shows a reader where the coverage
           divides.
           A claim is a sentence -- 150 to 170 characters in practice -- so it
           is stacked and allowed to wrap, not laid out as chips in a row. As a
           chip it was `truncate`d to a fragment plus an ellipsis, which showed
           about a fifth of the claim and read as a bug; and because a badge is
           `whitespace-nowrap`, the un-wrapped sentence set a min-content width
           of 849px, which the grid track then had to honour. That is what
           pushed the whole mobile page sideways. `max-w-full` was there to
           stop it and could not: percentage max-widths resolve against an
           indefinite size during intrinsic sizing, so it was ignored at exactly
           the moment it was needed. Wrapping text has no such problem -- its
           min-content is one word. -->
      <div
        v-if="claims.length"
        class="space-y-1 pt-0.5"
      >
        <UTooltip
          v-for="(claim, index) in claims"
          :key="index"
          :text="$t('story.claimBackedBy', {
            outlets: (claim.outlet_slugs ?? []).map(nameOf).join(', ')
          })"
        >
          <UBadge
            variant="soft"
            size="sm"
            class="max-w-full whitespace-normal text-left leading-snug"
          >
            {{ claim.claim }}
          </UBadge>
        </UTooltip>
      </div>
    </div>

    <!-- Syndication made visible: several mastheads carrying one newsroom's
         text is the illusion of plural coverage this product exists to
         expose (CLAUDE.md 1.2). Each copy still links out, because a reader
         may only have access to one of them. -->
    <p
      v-if="copies.length"
      class="border-t border-default pt-2 text-xs text-muted"
    >
      {{ $t('story.alsoAt') }}
      <span
        v-for="copy in copies"
        :key="copy.id"
        class="repost"
      >
        <a
          :href="copy.url"
          target="_blank"
          rel="noopener"
          class="underline"
        >{{ copy.outlet.name }}</a>
      </span>
    </p>

    <!-- The publisher re-ran this same text under another headline. Not a
         second article, so it gets no card -- but saying so is the honest move
         for a product whose whole point is that republication is not coverage
         (CLAUDE.md 1.2). -->
    <p
      v-if="reruns.length"
      class="border-t border-default pt-2 text-xs text-muted"
    >
      {{ $t('story.alsoPublishedAs') }}
      <span
        v-for="rerun in reruns"
        :key="rerun.id"
        class="repost"
      >
        <a
          :href="rerun.url"
          target="_blank"
          rel="noopener"
          class="underline"
        >{{ rerun.title }}</a>
      </span>
    </p>
  </article>
</template>

<style scoped>
/* Separators in CSS rather than in the template: joining the names in markup
   means either a linter fight over line breaks or a space before every comma. */
.repost:not(:last-child)::after {
  content: ', ';
}
</style>
