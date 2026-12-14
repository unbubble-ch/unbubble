<script setup lang="ts">
import { LANGUAGES, swissDateFormat } from '#shared/domain/locales'
import { blindSpotSides } from '#shared/domain/flags'
import { archiveFormat, dayPath, parseIsoDay } from '#shared/domain/archive'
import type { StoryMember } from '~/composables/useStoryMembers'
import { getStoryQuery } from '~/client/@pinia/colada.gen'

const route = useRoute()
const { t, locale } = useI18n()
const localePath = useLocalePath()
const slug = computed(() => String(route.params.slug))

const { data: story, isPending, error, refresh } = useQuery(
  () => transportIndependentQuery(
    getStoryQuery({ path: { slug: slug.value }, query: { lang: locale.value } })
  )
)
useNotFound(error, refresh, 'Story not found')

/**
 * A merged story answers under its old slug with the story it was folded into
 * (`merged_into` on the API side). The old address keeps working, but it must
 * not become a second URL for the same page, so the reader is sent on with a
 * permanent redirect the moment the API's slug differs from the one typed.
 */
const keeperPath = computed(() => {
  const served = story.value?.slug
  return served && served !== slug.value ? localePath(`/story/${served}`) : null
})
// `navigateTo` needs the Nuxt instance, and by the time a prefetch or a
// watcher runs, setup has returned and the instance is gone from the call
// stack (Nuxt E1001). `runWithContext` puts it back for the one call.
const nuxtApp = useNuxtApp()
if (import.meta.server) {
  onServerPrefetch(async () => {
    await refresh().catch(() => undefined)
    if (keeperPath.value) {
      await nuxtApp.runWithContext(() =>
        navigateTo(keeperPath.value!, { redirectCode: 301, replace: true })
      )
    }
  })
} else {
  watch(keeperPath, (path) => {
    if (path) nuxtApp.runWithContext(() => navigateTo(path, { replace: true }))
  }, { immediate: true })
}

/**
 * A story shared into a chat should arrive as a card, not a bare link — and for
 * a product whose distribution is word of mouth in three language regions, the
 * preview *is* the pitch.
 *
 * `og:type` is `article` rather than `website`, but note what it is not: we do
 * not emit `article:author` or `article:publisher`, because the article is not
 * ours and the synthesis is not journalism attributable to a byline. The image
 * is drawn by us (`/og/{locale}/story/{slug}.png`): the headline, the counts,
 * the tally and the language regions. It used to be the lead article's own
 * preview picture, which put one publisher's photograph under our name on a
 * card about eight newsrooms.
 *
 * The description is cut to a sentence boundary near 200 characters: the
 * shared-facts paragraph runs to 600, and every platform truncates mid-word.
 */
const origin = useSiteOrigin()

// The CollectionPage structured data rides along; why it is not a
// NewsArticle is in `utils/storyJsonLd.ts`.
usePageHead({ data: story, error, refresh }, (value) => {
  const pageUrl = `${origin}/${locale.value}/story/${slug.value}`
  const cardUrl = `${origin}/og/${locale.value}/story/${slug.value}.png`
  const summary = clampDescription(value.synthesis?.shared_facts ?? value.summary) ?? t('site.description')
  return {
    seo: {
      title: value.title,
      description: summary,
      ogType: 'article',
      ogTitle: value.title,
      ogDescription: summary,
      ogUrl: pageUrl,
      ogImage: cardUrl,
      ogImageWidth: 1200,
      ogImageHeight: 630,
      ogImageAlt: value.title,
      ogSiteName: t('site.name'),
      twitterCard: 'summary_large_image',
      twitterTitle: value.title,
      twitterDescription: summary,
      twitterImage: cardUrl
    },
    jsonLd: storyJsonLd(value, locale.value, origin)
  }
})

const outlets = computed(() => story.value?.outlets ?? [])
const renderedAt = useRenderedAt()
const age = computed(() => relativeAge(story.value?.first_published_at, locale.value, renderedAt.value))

/**
 * The facts in the side column, all from the member articles: who filed first
 * and last, how many pieces are opinion, how many sit behind a paywall.
 */
const {
  reports, publishedAt, firstReport, lastReport, opinionCount, paywalledCount, anchoredSlugs
} = useStoryMembers(story)

const timeFormat = computed(() =>
  swissDateFormat(locale.value, { weekday: 'short', hour: '2-digit', minute: '2-digit' })
)
const clock = (member: StoryMember) => timeFormat.value.format(new Date(publishedAt(member)))
/** «So., 20:56 – Mo., 11:05»: when the coverage began and when it last moved. */
const period = computed(() => {
  const first = firstReport.value
  if (!first) return ''
  const last = lastReport.value
  if (!last || last === first) return clock(first)
  return `${clock(first)} – ${clock(last)}`
})

/**
 * The day the archive files this story under, as the API names it: the page
 * does not work out a Swiss day of its own, so the link cannot point at a day
 * on which the archive does not list the story.
 */
const archiveDay = computed(() => {
  const day = story.value?.archive_date ? parseIsoDay(story.value.archive_date) : null
  return day ? { label: archiveFormat(locale.value).date(day), to: localePath(dayPath(day)) } : null
})

const regions = computed(() => {
  const counts = story.value?.coverage?.by_language ?? {}
  const totals = story.value?.coverage?.newsrooms_tracked ?? {}
  return LANGUAGES.map(code => ({
    code,
    count: counts[code] ?? 0,
    total: totals[code] ?? 0
  }))
})

const { markStory } = useReadMarks()
onMounted(() => markStory(slug.value))
watch(slug, value => markStory(value))

// Which blocks readers reach, and whether they stayed long enough to read.
const page = ref<HTMLElement | null>(null)
useSectionsSeen('story-section-seen', page, story)
useStoryEngaged(story)

const flags = computed(() => story.value?.coverage?.flags ?? [])
const gapSides = computed(() => blindSpotSides(flags.value))
</script>

<template>
  <div
    ref="page"
    class="py-6"
  >
    <div
      v-if="isPending"
      class="space-y-4"
    >
      <USkeleton class="h-10 w-3/4" />
      <USkeleton class="h-40 w-full" />
    </div>

    <UAlert
      v-else-if="error"
      color="error"
      variant="subtle"
      :title="$t('common.error')"
    />

    <template v-else-if="story">
      <!-- The head: the measured facts in one line, then the neutral, generated
           headline. The member headlines keep their own voices further down. -->
      <!-- The head: the counts and the age on one line, then the neutral
           generated headline. No picture here, tried and removed the same day
           (owner, 2026-09-07): only the lead article's image is available, and
           one newsroom's photograph under our headline adopts that newsroom's
           framing on the page whose job is to compare framings -- while
           pushing the instruments below the fold. Per-article thumbnails in
           the source list would be the honest form, once the API carries them. -->
      <header class="space-y-3 pb-6">
        <p class="eyebrow flex justify-between gap-4">
          <span>
            {{ $t('story.articleCount', { n: story.article_count }, story.article_count) }}
            · {{ $t('story.newsroomCount', { n: story.newsroom_count }, story.newsroom_count) }}
          </span>
          <span class="flex shrink-0 items-center gap-3">
            <span
              v-if="age"
              class="normal-case tracking-normal"
            >{{ age }}</span>
            <StoryShare :title="story.title" />
          </span>
        </p>
        <!-- No «KI» mark here. The headline is the synthesis's own text and
             machine-written whenever one exists, but a mark on display type
             was either loud or meaningless; the inventory on /ai says the
             headline is written by a model. -->
        <h1 class="headline max-w-[840px] text-3xl sm:text-4xl lg:text-[2.7rem]">
          {{ story.title }}
        </h1>
      </header>

      <!-- The instrument: where the covering newsrooms sit, and which language
           regions they come from. Above the text, because the shape of the
           coverage is what this page adds to the articles it links to. -->
      <section
        data-section="instrument"
        class="grid gap-8 border-y border-ink-950 py-5 md:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] md:gap-12"
      >
        <div>
          <p class="eyebrow">
            {{ $t('spectrum.title') }}
          </p>
          <div class="mt-4 max-w-[520px]">
            <LeanDots
              :outlets="outlets"
              :flags="flags"
              size="lg"
              labels
            />
          </div>
          <!-- The legend beneath the instrument it explains. It carries what
               the marks deliberately no longer do: one dot is one newsroom,
               and where its classification comes from is in the hover and on
               the newsroom's page. -->
          <p class="mt-3 text-xs text-muted">
            {{ $t('spectrum.legend') }}
          </p>
        </div>
        <div>
          <p class="eyebrow">
            {{ $t('story.languageRegions') }}
          </p>
          <div class="mt-3 flex items-center gap-5">
            <RegionMap
              :by-language="story.coverage?.by_language"
              :tracked="story.coverage?.newsrooms_tracked"
              :size="130"
            />
            <dl class="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-note">
              <template
                v-for="region in regions"
                :key="region.code"
              >
                <dt
                  class="tabular-nums font-semibold"
                  :class="region.count ? 'text-default' : 'text-muted'"
                >
                  {{ region.count }}<span class="font-normal text-muted"> / {{ region.total }}</span>
                </dt>
                <dd
                  :class="region.count ? 'text-default' : 'text-muted'"
                >
                  {{ $t('coverage.region_' + region.code) }}
                </dd>
              </template>
            </dl>
          </div>
        </div>
      </section>

      <!-- The text, then the facts beside it. A story page never depends on
           the hardest model call succeeding: with no approved synthesis the
           page still renders from its member articles (docs/ARCHITECTURE.md 7.3). -->
      <div class="grid gap-10 py-8 lg:grid-cols-[minmax(0,640px)_minmax(0,1fr)] lg:gap-14">
        <div class="min-w-0 space-y-8">
          <UAlert
            v-if="!story.synthesis"
            color="neutral"
            variant="subtle"
            icon="i-lucide-clock"
            :title="$t('story.synthesisPending')"
            :description="$t('story.synthesisPendingHint')"
          />
          <template v-else>
            <!-- What happened first, in the serif; who framed it how, second. -->
            <!-- The same rubric grammar as the front page: thick bar, the
                 section name as an inverted tag. Column labels inside the
                 instrument row above stay plain caps -- tag = section, plain
                 caps = column. -->
            <section
              data-section="shared-facts"
              class="section-bar pt-3"
            >
              <h2 class="section-tag mb-4">
                {{ $t('story.sharedFacts') }}
              </h2>
              <p class="prose-serif text-feature text-default">
                {{ story.synthesis.shared_facts }}<AiMark />
              </p>
            </section>
            <StoryInsight
              :insight="story.synthesis.insight ?? ''"
              :outlets="outlets"
              :anchored="anchoredSlugs"
              data-section="insight"
            />
          </template>
        </div>

        <!-- The facts beside the text. On a tablet the two halves sit side by
             side beneath the text; in the wide layout they stack in the side
             column. -->
        <aside class="grid gap-8 border-t border-default pt-5 text-note md:grid-cols-2 lg:grid-cols-1 lg:border-t-0 lg:border-l lg:pl-8 lg:pt-0">
          <dl class="grid grid-cols-[auto_1fr] content-start gap-x-4 gap-y-1.5">
            <template v-if="firstReport && lastReport">
              <dt class="text-muted">
                {{ $t('story.period') }}
              </dt>
              <dd class="text-default tabular-nums">
                {{ period }}
              </dd>
            </template>
            <template v-if="archiveDay">
              <dt class="text-muted">
                {{ $t('archive.storyDay') }}
              </dt>
              <dd>
                <NuxtLink
                  :to="archiveDay.to"
                  class="text-default underline decoration-hairline underline-offset-2 hover:decoration-current"
                >{{ archiveDay.label }}</NuxtLink>
              </dd>
            </template>
            <template v-if="firstReport">
              <dt class="text-muted">
                {{ $t('story.firstReporter') }}
              </dt>
              <dd class="text-default">
                {{ firstReport.source.outlet.name }}
              </dd>
            </template>
            <dt class="text-muted">
              {{ $t('story.opinion') }}
            </dt>
            <dd class="text-default">
              {{ $t('story.ofArticles', { n: opinionCount, total: reports.length }) }}
            </dd>
            <dt class="text-muted">
              {{ $t('story.paywalled') }}
            </dt>
            <dd class="text-default">
              {{ $t('story.ofArticles', { n: paywalledCount, total: reports.length }) }}
            </dd>
            <template v-if="story.coverage">
              <dt class="text-muted">
                {{ $t('story.publicPrivate') }}
              </dt>
              <dd class="text-default tabular-nums">
                {{ story.coverage.public_newsrooms }} / {{ story.coverage.private_newsrooms }}
              </dd>
            </template>
          </dl>

          <div>
            <!-- What is missing: the one section unique to unbubble, generated
                 and validated by the region guardrail. The side nobody reported
                 from is stated first, in the marker. -->
            <div
              v-if="gapSides.length || story.synthesis?.blind_spots"
              data-section="blind-spots"
              class="section-bar pt-3 text-default"
            >
              <h2 class="section-tag mb-3">
                {{ $t('story.blindSpots') }}
              </h2>
              <p class="leading-relaxed">
                <template
                  v-for="side in gapSides"
                  :key="side"
                >
                  <mark>{{ $t(side === 'left' ? 'spectrum.gapLeft' : 'spectrum.gapRight') }}.</mark>{{ ' ' }}
                </template>
                <!-- The side nobody reported from is counted, not written, so
                     the mark follows the model's sentences and not the whole
                     paragraph. -->
                <template v-if="story.synthesis?.blind_spots">
                  {{ story.synthesis.blind_spots }}<AiMark size="sm" />
                </template>
              </p>
            </div>

            <p class="mt-5 text-xs text-muted">
              {{ $t('story.noVerdict') }}
              <ULink
                :to="localePath('/methodik')"
                class="underline decoration-hairline underline-offset-2 hover:decoration-current"
              >{{ $t('story.howWeMeasure') }}</ULink>
            </p>
          </div>
        </aside>
      </div>

      <SourceGroups
        :story="story"
        data-section="sources"
      />

      <!-- Other stories on the same subject: the step before this one and
           the steps after it. After the articles, which stay the page's
           main way out. -->
      <RelatedStories
        :story="story"
        class="mt-12"
        data-section="related"
      />

      <p
        class="mt-10"
        data-section="end"
      >
        <NuxtLink
          :to="localePath('/')"
          class="text-sm text-muted hover:text-default"
        >← {{ $t('nav.feed') }}</NuxtLink>
      </p>
    </template>
  </div>
</template>
