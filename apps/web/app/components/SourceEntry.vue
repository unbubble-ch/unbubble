<script setup lang="ts">
import type { OutletRead, StorySource, SynthesisRead } from '~/client'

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
 * Two voices, two columns, one rule for telling them apart (CLAUDE.md 1.3):
 * the headline and the abstract are the newsroom's text, set in the serif and
 * hotlinked out; «Einordnung» is unbubble's paraphrase, set in the grotesk and
 * labelled. The abstract is the publisher's own teaser when the reader can
 * read it, else our one-line gist in the reader's language.
 */
const props = defineProps<{
  source: StorySource
  article: NonNullable<StorySource['article']>
  perspective?: NonNullable<SynthesisRead['perspectives']>[number]
  outlets: OutletRead[]
  /** Which fact the surrounding grouping leaves implicit, so it is shown here. */
  show?: 'region' | 'position' | 'both'
  /** Published before every other member of this story. */
  first?: boolean
  /** A piece about the story's subject that is not a report of its event. */
  commentary?: boolean
  /** A later article from a newsroom whose reading already stands on an earlier row. */
  followUp?: boolean
}>()

const { locale, t } = useI18n()
const localePath = useLocalePath()

const article = computed(() => props.article)
const renderedAt = useState<number>('rendered-at', () => Date.now())
const age = computed(() => relativeAge(article.value.published_at, locale.value, renderedAt.value))
const show = computed(() => props.show ?? 'region')
const limitedAssessment = computed(() =>
  props.perspective?.evidence_scope && props.perspective.evidence_scope !== 'full_text'
)
const limitedAssessmentHint = computed(() =>
  props.perspective?.evidence_scope === 'public_preview'
    ? t('story.limitedAssessmentPreviewHint')
    : t('story.limitedAssessmentTruncatedHint')
)

const region = computed(() => t(`coverage.region_${props.source.outlet.language}`))

/** «Mitte» for a measured title, «Links · eingestuft» for one we classified ourselves. */
const position = computed(() => {
  const rating = leanRating(props.source.outlet)
  if (!rating) return null
  if (rating.value != null) {
    const o = props.source.outlet
    const zone = rating.value <= (o.lean_left_max ?? -15) ? 'left' : rating.value >= (o.lean_right_min ?? 15) ? 'right' : 'centre'
    return t(`coverage.${zone}`)
  }
  return rating.side ? `${t(`coverage.${rating.side}`)} · ${t('spectrum.classified')}` : null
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
</script>

<template>
  <article class="grid gap-x-10 gap-y-3 py-5 lg:grid-cols-12">
    <!-- The newsroom's words. -->
    <div class="min-w-0 lg:col-span-7">
      <div class="flex flex-wrap items-center gap-x-2 gap-y-1 text-[12.5px] text-muted">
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
        <span
          v-if="first"
          class="font-medium text-default"
        >· {{ $t('story.firstToReport') }}</span>
        <span
          v-if="read"
          class="text-dimmed"
        >· {{ $t('story.read') }}</span>
        <span
          v-if="commentary"
          class="border border-default px-1.5 text-[10.5px] uppercase tracking-[0.06em]"
          :title="$t('story.commentaryHint')"
        >{{ $t('story.commentary') }}</span>
        <span
          v-if="article.is_opinion"
          class="border border-default px-1.5 text-[10.5px] uppercase tracking-[0.06em]"
        >{{ $t('story.opinion') }}</span>
        <span
          v-if="article.paywalled"
          class="border border-default px-1.5 text-[10.5px] uppercase tracking-[0.06em]"
        >{{ $t('story.paywalled') }}</span>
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
          class="headline text-[20px] group-hover:underline decoration-1 underline-offset-4"
          :class="read ? 'text-muted' : ''"
          :lang="article.title_translated ? locale : article.language"
        >
          {{ article.title_translated || article.title }}
        </h3>
      </a>

      <!-- The article's own abstract, in its own language. -->
      <p
        v-if="abstract"
        class="prose-serif mt-2 text-[15.5px]"
        :class="read ? 'text-muted' : 'text-default'"
        :lang="abstractIsTeaser ? article.language : locale"
      >
        {{ abstract }}
      </p>

      <!-- Syndication made visible: several mastheads carrying one text is the
           illusion of plural coverage this product exists to expose. -->
      <p
        v-if="copies.length"
        class="mt-2 text-[12px] text-muted"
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
          class="underline decoration-[var(--color-hairline)] underline-offset-2 hover:decoration-current"
        >{{ copy.outlet.name }}</a></span>
      </p>
      <p
        v-if="reruns.length"
        class="mt-1 text-[12px] text-muted"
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
          class="underline decoration-[var(--color-hairline)] underline-offset-2 hover:decoration-current"
        >{{ rerun.title }}</a></span>
      </p>
    </div>

    <!-- unbubble's reading, beside it and labelled. -->
    <div
      v-if="perspective"
      class="min-w-0 border-t border-default pt-3 lg:col-span-5 lg:border-t-0 lg:border-l lg:pl-8 lg:pt-0"
    >
      <div class="mb-1.5 flex flex-wrap items-center gap-2">
        <p class="eyebrow !text-[10.5px]">
          {{ $t('story.ourAssessment') }}
        </p>
        <mark
          v-if="limitedAssessment"
          class="px-1.5 py-0.5 text-[10.5px] leading-none"
          :title="limitedAssessmentHint"
        >{{ $t('story.limitedAssessment') }}</mark>
      </div>
      <!-- A step smaller than the newsroom's abstract beside it: our reading
           is the secondary voice on this row and must not outweigh the
           article it reads. -->
      <p class="text-[12.5px] leading-[1.5] text-ink-700">
        {{ perspective.text }}
      </p>
      <!-- Quotes stay in their original language on purpose. -->
      <blockquote
        v-if="perspective.quote"
        class="mt-2 border-l border-ink-950 pl-3 font-serif text-[14px] italic text-default"
        :lang="article.language"
      >
        {{ perspective.quote }}
      </blockquote>
    </div>
    <!-- A commentary has no reading of ours by design. A reporting article may
         also lack one when the available evidence could not support a
         defensible framing assessment. The article and outbound link still
         belong on the page: silently hiding an outlet while counting its
         political side makes the coverage instrument impossible to verify. -->
    <div
      v-else
      class="min-w-0 border-t border-default pt-3 lg:col-span-5 lg:border-t-0 lg:border-l lg:pl-8 lg:pt-0"
    >
      <p class="eyebrow mb-1.5 !text-[10.5px]">
        {{ commentary ? $t('story.commentary') : followUp ? $t('story.ourAssessment') : $t('story.assessmentUnavailable') }}
      </p>
      <p class="text-[12.5px] leading-[1.5] text-muted">
        {{ commentary ? $t('story.noAssessmentCommentary') : followUp ? $t('story.sameNewsroomNote') : $t('story.assessmentUnavailableHint') }}
      </p>
    </div>
  </article>
</template>

<style scoped>
.repost:not(:last-child)::after {
  content: ', ';
}
</style>
