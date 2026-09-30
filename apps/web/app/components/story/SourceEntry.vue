<script setup lang="ts">
import { swissDateFormat } from '#shared/domain/locales'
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
  /** When the story's first report appeared, so an earlier commentary can say so. */
  storyStart?: string | null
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

/** The same abstract rule for the desk's further pieces, which are not `article`. */
function abstractOf(item: NonNullable<StorySource['article']>): { text: string, lang: string } | null {
  const own = item.teaser?.trim() || null
  if (own && item.language === locale.value) return { text: own, lang: item.language }
  const text = item.gist || own
  return text ? { text, lang: item.gist ? locale.value : item.language } : null
}

const copies = computed(() =>
  props.article.id === props.source.article?.id ? props.source.syndicated_copies ?? [] : []
)
const reruns = computed(() => props.article.republished_as ?? [])

const { isArticleRead } = useReadMarks()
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

/**
 * A piece on the subject may appear before anyone reported the event: an
 * essay on a vote a week before the result (docs/decisions/0023). «vor 9
 * Tagen» beside it would read as if it reacted to the event, so it carries its
 * date and says it came first.
 */
function earlierDate(item: NonNullable<StorySource['article']>): string | null {
  if (!props.storyStart || !item.published_at) return null
  const published = new Date(item.published_at)
  if (published >= new Date(props.storyStart)) return null
  return swissDateFormat(locale.value, { day: 'numeric', month: 'long' }).format(published)
}
const leadEarlier = computed(() => (props.commentary ? earlierDate(article.value) : null))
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
        <!-- «Meinung» is the opinion flag, beside the kind of placement: a
             piece on the subject may be an analysis or an interview, and
             only an argued position wears this one. -->
        <UTooltip
          v-if="article.is_opinion"
          :text="commentary ? $t('story.opinionOnTopicHint') : $t('story.opinionHint')"
        >
          <span :class="TAG">{{ $t('story.opinion') }}</span>
        </UTooltip>
        <UTooltip
          v-if="article.paywalled"
          :text="$t('story.paywalledHint')"
        >
          <span :class="TAG">{{ $t('story.paywalled') }}</span>
        </UTooltip>
        <UTooltip
          v-if="leadEarlier"
          :text="$t('story.publishedBeforeHint')"
        >
          <span class="ml-auto shrink-0 tabular-nums">{{ $t('story.publishedBefore', { date: leadEarlier }) }}</span>
        </UTooltip>
        <span
          v-else-if="age"
          class="ml-auto shrink-0 tabular-nums"
        >{{ age }}</span>
      </div>

      <OutboundLink
        :href="article.url"
        :outlet="source.outlet"
        :article="article"
        placement="lead"
        class="group mt-2 block"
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
      </OutboundLink>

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
        ><OutboundLink
          :href="copy.url"
          :outlet="copy.outlet"
          :article="copy"
          placement="copy"
          class="underline decoration-hairline underline-offset-2 hover:decoration-current"
        >{{ copy.outlet.name }}</OutboundLink></span>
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
        ><OutboundLink
          :href="rerun.url"
          :outlet="rerun.outlet"
          :article="rerun"
          placement="rerun"
          class="underline decoration-hairline underline-offset-2 hover:decoration-current"
        >{{ rerun.title }}</OutboundLink></span>
      </p>

      <!-- The newsroom's further pieces, inside the same block and without
           a rule between them: one desk, one reading. Its commentary sits in
           the same list, tagged, so a reader sees the newsroom's reporting and
           its opinion together without the two being counted alike. -->
      <!-- The desk's further pieces follow the lead's own anatomy one size
           down: a meta line with the tags at the left and the age at the right
           edge, then the headline in the serif. Each piece carries its own
           short rule with a gap to the next, so they read as distinct items,
           and nothing is greyed -- on this page grey means "already read". -->
      <ul
        v-if="more.length || commentaries.length"
        class="mt-4 space-y-3"
      >
        <li
          v-for="item in [...more, ...commentaries]"
          :key="item.id"
          class="border-l border-default pl-4"
        >
          <div class="flex items-center gap-x-2 text-meta text-muted">
            <UTooltip
              v-if="commentaries.includes(item)"
              :text="$t('story.commentaryHint')"
            >
              <span :class="TAG">{{ $t('story.commentary') }}</span>
            </UTooltip>
            <UTooltip
              v-if="item.is_opinion"
              :text="commentaries.includes(item) ? $t('story.opinionOnTopicHint') : $t('story.opinionHint')"
            >
              <span :class="TAG">{{ $t('story.opinion') }}</span>
            </UTooltip>
            <UTooltip
              v-if="item.paywalled"
              :text="$t('story.paywalledHint')"
            >
              <span :class="TAG">{{ $t('story.paywalled') }}</span>
            </UTooltip>
            <span
              v-if="isArticleRead(item.id)"
              class="text-dimmed"
            >{{ $t('story.read') }}</span>
            <UTooltip
              v-if="commentaries.includes(item) && earlierDate(item)"
              :text="$t('story.publishedBeforeHint')"
            >
              <span class="ml-auto shrink-0 tabular-nums">{{ $t('story.publishedBefore', { date: earlierDate(item) }) }}</span>
            </UTooltip>
            <span
              v-else-if="ageOf(item)"
              class="ml-auto shrink-0 tabular-nums"
            >{{ ageOf(item) }}</span>
          </div>
          <OutboundLink
            :href="item.url"
            :outlet="item.outlet"
            :article="item"
            placement="more"
            class="headline mt-1 block text-read hover:underline decoration-1 underline-offset-4"
            :class="isArticleRead(item.id) ? 'text-muted' : 'text-default'"
            :lang="item.title_translated ? locale : item.language"
          >
            {{ item.title_translated || item.title }}
          </OutboundLink>
          <!-- The piece's abstract, a step below the lead's, under the same rule. -->
          <p
            v-if="abstractOf(item)"
            class="prose-serif mt-1 text-note"
            :class="isArticleRead(item.id) ? 'text-muted' : 'text-default'"
            :lang="abstractOf(item)?.lang"
          >
            {{ abstractOf(item)?.text }}
          </p>
        </li>
      </ul>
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
        {{ leadPerspective.text }}<AiMark
          kind="assessment"
          size="sm"
        />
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
          {{ commentaryPerspective.text }}<AiMark
            kind="assessment"
            size="sm"
          />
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
