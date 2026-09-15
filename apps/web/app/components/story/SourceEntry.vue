<script setup lang="ts">
import { leanRating, outletZone } from '#shared/domain/spectrum'
import type { StorySource, SynthesisRead } from '~/client'

/**
 * One article in the source list: the newsroom's own words on the left,
 * unbubble's reading of them on the right.
 *
 * The entry shows only what the grouping around it does not already say. In
 * the position lens every entry of a group is «Mitte», so the meta line names
 * the language region instead; in the region lens it names the position; in
 * the chronological lens it names both. fög value, quality score and owner are
 * not here at all -- they are the outlet's facts, on the outlet's profile.
 *
 * Two voices, two columns, one rule for telling them apart (docs/product.md 1.3):
 * the headline and the abstract are the newsroom's text, set in the serif and
 * hotlinked out; «Einordnung» is unbubble's paraphrase, set in the grotesk and
 * labelled. The abstract is the publisher's own teaser when the reader can
 * read it, else our one-line gist in the reader's language.
 */
const props = defineProps<{
  source: StorySource
  article: NonNullable<StorySource['article']>
  perspective?: NonNullable<SynthesisRead['perspectives']>[number]
  /** Which fact the surrounding grouping leaves implicit, so it is shown here. */
  show?: 'region' | 'position' | 'both'
  /** Published before every other member of this story. */
  first?: boolean
  /** A piece about the story's subject that is not a report of its event. */
  commentary?: boolean
  /** Further reports from the same newsroom; the reading beside covers them all. */
  more?: NonNullable<StorySource['article']>[]
  /** The newsroom's commentary pieces, when the lead is a report. */
  commentaries?: NonNullable<StorySource['article']>[]
  /** unbubble's reading of the commentary, written for the commentary alone. */
  commentaryPerspective?: NonNullable<SynthesisRead['perspectives']>[number]
}>()

const { locale, t } = useI18n()
const localePath = useLocalePath()

const article = computed(() => props.article)
const renderedAt = useRenderedAt()
const age = computed(() => relativeAge(article.value.published_at, locale.value, renderedAt.value))
const show = computed(() => props.show ?? 'region')
const limitedAssessment = computed(() =>
  leadPerspective.value?.evidence_scope && leadPerspective.value.evidence_scope !== 'full_text'
)
const limitedAssessmentHint = computed(() =>
  leadPerspective.value?.evidence_scope === 'public_preview'
    ? t('story.limitedAssessmentPreviewHint')
    : t('story.limitedAssessmentTruncatedHint')
)

const region = computed(() => t(`coverage.region_${props.source.outlet.language}`))

/** «Mitte» for a measured title, «Links · eingestuft» for one we classified ourselves. */
const position = computed(() => {
  const rating = leanRating(props.source.outlet)
  if (!rating) return null
  if (rating.value != null) return t(`coverage.${outletZone(props.source.outlet)}`)
  if (!rating.side) return null
  const side = t(`coverage.${rating.side}`)
  return `${side} · ${t('spectrum.classified')}`
})

/**
 * The abstract under the headline. The newsroom's own teaser when it is in
 * the reader's language -- the article itself speaking; otherwise our one-line
 * gist in the reader's language, because a French abstract under a German
 * headline read as "not translated" rather than as "the original".
 */
const teaser = computed(() => article.value.teaser?.trim() || null)
const abstractIsTeaser = computed(() => Boolean(teaser.value) && article.value.language === locale.value)
const abstract = computed(() => (abstractIsTeaser.value ? teaser.value : article.value.gist || teaser.value) ?? null)

const copies = computed(() =>
  props.article.id === props.source.article?.id ? props.source.syndicated_copies ?? [] : []
)
const reruns = computed(() => props.article.republished_as ?? [])

const { markArticle, isArticleRead } = useReadMarks()
const read = computed(() => isArticleRead(article.value.id))

/** The small uppercase tag every marker on the meta line wears; hover explains it. */
const TAG = 'cursor-help border border-default px-1.5 text-micro uppercase tracking-[0.06em]'

const more = computed(() => props.more ?? [])
const commentaries = computed(() => props.commentaries ?? [])
/** The reading shown beside the lead: the commentary's own when the lead is one. */
const leadPerspective = computed(() => (props.commentary ? props.commentaryPerspective : props.perspective))
/** How many pieces the one reading beside this block speaks for. */
const deskSize = computed(() => 1 + more.value.length)
const ageOf = (item: NonNullable<StorySource['article']>) =>
  relativeAge(item.published_at, locale.value, renderedAt.value)
</script>

<template>
  <article class="grid gap-x-10 gap-y-3 py-5 lg:grid-cols-12">
    <!-- The newsroom's words. -->
    <div class="min-w-0 lg:col-span-7">
      <div class="flex flex-wrap items-center gap-x-2 gap-y-1 text-meta text-muted">
        <OutletFavicon
          :src="source.outlet.favicon_url"
          :name="source.outlet.name"
          :size="18"
        />
        <ULink
          :to="localePath(`/outlet/${source.outlet.slug}`)"
          class="font-semibold text-default hover:underline"
        >
          {{ source.outlet.name }}
        </ULink>
        <span v-if="show !== 'position'">· {{ region }}</span>
        <span v-if="show !== 'region' && position">· {{ position }}</span>
        <UTooltip
          v-if="first"
          :text="$t('story.firstToReportHint')"
        >
          <span class="font-medium text-default">· {{ $t('story.firstToReport') }}</span>
        </UTooltip>
        <span
          v-if="read"
          class="text-dimmed"
        >· {{ $t('story.read') }}</span>
        <!-- Every tag explains itself on hover: a reader meeting «Bezahlartikel»
             or «Kommentar» for the first time should not have to find the
             methodology page to learn what it changes. -->
        <UTooltip
          v-if="commentary"
          :text="$t('story.commentaryHint')"
        >
          <span :class="TAG">{{ $t('story.commentary') }}</span>
        </UTooltip>
        <UTooltip
          v-if="article.is_opinion && !commentary"
          :text="$t('story.opinionHint')"
        >
          <span :class="TAG">{{ $t('story.opinion') }}</span>
        </UTooltip>
        <UTooltip
          v-if="article.paywalled"
          :text="$t('story.paywalledHint')"
        >
          <span :class="TAG">{{ $t('story.paywalled') }}</span>
        </UTooltip>
        <span
          v-if="age"
          class="ml-auto shrink-0 tabular-nums"
        >{{ age }}</span>
      </div>

      <a
        :href="article.url"
        target="_blank"
        rel="noopener"
        class="group mt-2 block"
        @click="markArticle(article.id)"
        @auxclick="markArticle(article.id)"
      >
        <!-- h3, not h4: the group label beside this is a paragraph, so the
             next heading level under «Die Artikel» (h2) is three. -->
        <h3
          class="headline text-feature group-hover:underline decoration-1 underline-offset-4"
          :class="read ? 'text-muted' : ''"
          :lang="article.title_translated ? locale : article.language"
        >
          {{ article.title_translated || article.title }}
        </h3>
      </a>

      <!-- The article's own abstract, in its own language. -->
      <p
        v-if="abstract"
        class="prose-serif mt-2 text-read"
        :class="read ? 'text-muted' : 'text-default'"
        :lang="abstractIsTeaser ? article.language : locale"
      >
        {{ abstract }}
      </p>

      <!-- Syndication made visible: several mastheads carrying one text is the
           illusion of plural coverage this product exists to expose. -->
      <p
        v-if="copies.length"
        class="mt-2 text-meta text-muted"
      >
        {{ $t('story.alsoAt') }}
        <span
          v-for="copy in copies"
          :key="copy.id"
          class="repost"
        ><a
          :href="copy.url"
          target="_blank"
          rel="noopener"
          class="underline decoration-hairline underline-offset-2 hover:decoration-current"
        >{{ copy.outlet.name }}</a></span>
      </p>
      <p
        v-if="reruns.length"
        class="mt-1 text-meta text-muted"
      >
        {{ $t('story.alsoPublishedAs') }}
        <span
          v-for="rerun in reruns"
          :key="rerun.id"
          class="repost"
        ><a
          :href="rerun.url"
          target="_blank"
          rel="noopener"
          class="underline decoration-hairline underline-offset-2 hover:decoration-current"
        >{{ rerun.title }}</a></span>
      </p>

      <!-- The newsroom's further pieces, inside the same block and without
           a rule between them: one desk, one reading. Its commentary sits in
           the same list, tagged, so a reader sees the newsroom's reporting and
           its opinion together without the two being counted alike. -->
      <!-- One tone down from the lead: regular-weight serif in the muted ink,
           no label. The indent and the rule say "same desk"; a caps label on
           top competed with the lead headline for attention (owner, 2026-09-15). -->
      <div
        v-if="more.length || commentaries.length"
        class="mt-4 border-l border-default pl-4"
      >
        <ul
          v-if="more.length"
          class="space-y-2"
        >
          <li
            v-for="item in more"
            :key="item.id"
            class="text-read leading-snug"
          >
            <a
              :href="item.url"
              target="_blank"
              rel="noopener"
              class="prose-serif hover:underline decoration-1 underline-offset-4"
              :class="isArticleRead(item.id) ? 'text-dimmed' : 'text-ink-700'"
              :lang="item.title_translated ? locale : item.language"
              @click="markArticle(item.id)"
              @auxclick="markArticle(item.id)"
            >{{ item.title_translated || item.title }}</a>
            <span class="ml-2 inline-flex items-baseline gap-2 whitespace-nowrap align-baseline">
              <UTooltip
                v-if="item.is_opinion"
                :text="$t('story.opinionHint')"
              >
                <span :class="`${TAG} text-muted`">{{ $t('story.opinion') }}</span>
              </UTooltip>
              <UTooltip
                v-if="item.paywalled"
                :text="$t('story.paywalledHint')"
              >
                <span :class="`${TAG} text-muted`">{{ $t('story.paywalled') }}</span>
              </UTooltip>
              <span
                v-if="ageOf(item)"
                class="text-meta tabular-nums text-muted"
              >{{ ageOf(item) }}</span>
            </span>
          </li>
        </ul>
        <!-- The commentary follows the reports after a breath; its tag says
             what it is, so it needs no heading of its own. -->
        <ul
          v-if="commentaries.length"
          class="space-y-2"
          :class="more.length ? 'mt-3' : ''"
        >
          <li
            v-for="item in commentaries"
            :key="item.id"
            class="text-read leading-snug"
          >
            <a
              :href="item.url"
              target="_blank"
              rel="noopener"
              class="prose-serif hover:underline decoration-1 underline-offset-4"
              :class="isArticleRead(item.id) ? 'text-dimmed' : 'text-ink-700'"
              :lang="item.title_translated ? locale : item.language"
              @click="markArticle(item.id)"
              @auxclick="markArticle(item.id)"
            >{{ item.title_translated || item.title }}</a>
            <span class="ml-2 inline-flex items-baseline gap-2 whitespace-nowrap align-baseline">
              <UTooltip :text="$t('story.commentaryHint')">
                <span :class="`${TAG} text-muted`">{{ $t('story.commentary') }}</span>
              </UTooltip>
              <UTooltip
                v-if="item.paywalled"
                :text="$t('story.paywalledHint')"
              >
                <span :class="`${TAG} text-muted`">{{ $t('story.paywalled') }}</span>
              </UTooltip>
              <span
                v-if="ageOf(item)"
                class="text-meta tabular-nums text-muted"
              >{{ ageOf(item) }}</span>
            </span>
          </li>
        </ul>
      </div>
    </div>

    <!-- unbubble's reading, beside it and labelled. -->
    <div
      v-if="leadPerspective"
      class="min-w-0 border-t border-default pt-3 lg:col-span-5 lg:border-t-0 lg:border-l lg:pl-8 lg:pt-0"
    >
      <div class="mb-1.5 flex flex-wrap items-center gap-2">
        <p class="eyebrow !text-micro">
          {{ commentary ? $t('story.commentaryAssessment') : $t('story.ourAssessment') }}
        </p>
        <UTooltip
          v-if="limitedAssessment"
          :text="limitedAssessmentHint"
        >
          <mark class="px-1.5 py-0.5 text-micro leading-none">{{ $t('story.limitedAssessment') }}</mark>
        </UTooltip>
      </div>
      <p
        v-if="more.length"
        class="mb-1.5 text-micro text-muted"
      >
        {{ $t('story.deskReadingNote', { n: deskSize }) }}
      </p>
      <!-- A step smaller than the newsroom's abstract beside it: our reading
           is the secondary voice on this row and must not outweigh the
           article it reads. -->
      <p class="text-meta leading-[1.5] text-ink-700">
        {{ leadPerspective.text }}
      </p>
      <!-- Quotes stay in their original language on purpose. -->
      <blockquote
        v-if="leadPerspective.quote"
        class="mt-2 border-l border-ink-950 pl-3 font-serif text-note italic text-default"
        :lang="article.language"
      >
        {{ leadPerspective.quote }}
      </blockquote>
      <!-- The commentary's own reading, under the reports' one, when the
           pipeline wrote it for the commentary alone. -->
      <div
        v-if="!commentary && commentaries.length && commentaryPerspective"
        class="mt-4 border-t border-default pt-3"
      >
        <p class="eyebrow mb-1.5 !text-micro">
          {{ $t('story.commentaryAssessment') }}
        </p>
        <p class="text-meta leading-[1.5] text-ink-700">
          {{ commentaryPerspective.text }}
        </p>
      </div>
    </div>
    <!-- An article may lack a reading when the available evidence could not
         support a defensible assessment, most often because only the preview
         of a paywalled piece was there to read. The article and outbound link
         still belong on the page: silently hiding an outlet while counting its
         political side makes the coverage instrument impossible to verify. -->
    <div
      v-else
      class="min-w-0 border-t border-default pt-3 lg:col-span-5 lg:border-t-0 lg:border-l lg:pl-8 lg:pt-0"
    >
      <p class="eyebrow mb-1.5 !text-micro">
        {{ $t('story.assessmentUnavailable') }}
      </p>
      <UTooltip :text="$t('story.assessmentUnavailableHint')">
        <p class="text-meta leading-[1.5] text-muted">
          {{ article.paywalled ? $t('story.assessmentUnavailablePaywalled') : $t('story.assessmentUnavailableHint') }}
        </p>
      </UTooltip>
    </div>
  </article>
</template>

<style scoped>
.repost:not(:last-child)::after {
  content: ', ';
}
</style>
