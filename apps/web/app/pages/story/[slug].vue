<script setup lang="ts">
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
const requestUrl = useRequestURL()
const origin = computed(() => requestUrl.origin)
const pageUrl = computed(() => `${origin.value}/${locale.value}/story/${slug.value}`)
const cardUrl = computed(() => `${origin.value}/og/${locale.value}/story/${slug.value}.png`)
const summary = computed(() => clampDescription(story.value?.synthesis?.shared_facts ?? story.value?.summary) ?? t('site.description'))

useSeoMeta({
  title: () => story.value?.title ?? t('common.loading'),
  description: summary,
  ogType: 'article',
  ogTitle: () => story.value?.title ?? t('site.name'),
  ogDescription: summary,
  ogUrl: pageUrl,
  ogImage: cardUrl,
  ogImageWidth: 1200,
  ogImageHeight: 630,
  ogImageAlt: () => story.value?.title ?? t('site.name'),
  ogSiteName: () => t('site.name'),
  twitterCard: 'summary_large_image',
  twitterTitle: () => story.value?.title ?? t('site.name'),
  twitterDescription: summary,
  twitterImage: cardUrl
})

// Structured data: a CollectionPage whose members are the publishers' articles,
// never a NewsArticle of ours. See the composable for why the type matters.
useStoryJsonLd(story, origin)

const outlets = computed(() => story.value?.outlets ?? [])
const renderedAt = useState<number>('rendered-at', () => Date.now())
const age = computed(() => relativeAge(story.value?.first_published_at, locale.value, renderedAt.value))

/**
 * The facts in the side column, all from the member articles: who filed first
 * and last, how many pieces are opinion, how many sit behind a paywall.
 */
type Member = { outlet: string, at: number, opinion: boolean, paywalled: boolean }
const members = computed<Member[]>(() =>
  (story.value?.sources ?? []).flatMap(source =>
    [source.article, ...(source.more_from_newsroom ?? [])]
      .filter((a): a is NonNullable<typeof a> => Boolean(a))
      .map(a => ({
        outlet: source.outlet.name,
        at: a.published_at ? Date.parse(a.published_at) : 0,
        opinion: Boolean(a.is_opinion),
        paywalled: Boolean(a.paywalled)
      }))
  )
)
const dated = computed(() => members.value.filter(m => m.at).sort((a, b) => a.at - b.at))
const first = computed(() => dated.value[0])
const last = computed(() => dated.value[dated.value.length - 1])
const opinionCount = computed(() => members.value.filter(m => m.opinion).length)
const paywalledCount = computed(() => members.value.filter(m => m.paywalled).length)

const timeFormat = computed(() =>
  new Intl.DateTimeFormat(locale.value === 'de' ? 'de-CH' : locale.value === 'fr' ? 'fr-CH' : 'it-CH', {
    weekday: 'short',
    hour: '2-digit',
    minute: '2-digit'
  })
)
const clock = (at: number) => timeFormat.value.format(new Date(at))
/** «So., 20:56 – Mo., 11:05»: when the coverage began and when it last moved. */
const period = computed(() => {
  if (!first.value) return ''
  if (!last.value || last.value === first.value) return clock(first.value.at)
  return `${clock(first.value.at)} – ${clock(last.value.at)}`
})

const regions = computed(() => {
  const counts = story.value?.coverage?.by_language ?? {}
  const totals = story.value?.coverage?.newsrooms_tracked ?? {}
  return (['de', 'fr', 'it'] as const).map(code => ({
    code,
    count: counts[code] ?? 0,
    total: totals[code] ?? 0
  }))
})

/**
 * Where a newsroom named in «Was auffällt» should send the reader: its own
 * article on this story, not its profile. The profile says who they are; the
 * claim in the paragraph is about what they wrote, and that is checkable only
 * against the piece itself. Keyed by outlet slug for every masthead that
 * appears in the story, so a Romandie masthead resolves to its own article.
 */
const articleUrls = computed<Record<string, string>>(() => {
  const out: Record<string, string> = {}
  for (const source of story.value?.sources ?? []) {
    for (const article of [source.article, ...(source.more_from_newsroom ?? [])]) {
      const slug = article?.outlet?.slug
      if (slug && article?.url && !out[slug]) out[slug] = article.url
    }
    if (source.article?.url && !out[source.outlet.slug]) out[source.outlet.slug] = source.article.url
  }
  for (const link of story.value?.commentary ?? []) {
    const slug = link.outlet.slug
    if (link.article?.url && !out[slug]) out[slug] = link.article.url
  }
  return out
})

const { markStory } = useReadMarks()
onMounted(() => markStory(slug.value))
watch(slug, value => markStory(value))

const flags = computed(() => story.value?.coverage?.flags ?? [])
const gapSides = computed(() => (['left', 'right'] as const).filter(side =>
  flags.value.includes(`${side}_absent`) || flags.value.includes(`for_the_${side}`)
))
</script>

<template>
  <div class="py-6">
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
        <h1 class="headline max-w-[840px] text-3xl sm:text-4xl lg:text-[2.7rem]">
          {{ story.title }}
        </h1>
      </header>

      <!-- The instrument: where the covering newsrooms sit, and which language
           regions they come from. Above the text, because the shape of the
           coverage is what this page adds to the articles it links to. -->
      <section class="grid gap-8 border-y border-ink-950 py-5 md:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] md:gap-12">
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
          <!-- The legend beneath the instrument it explains; every dot also
               names its newsroom on hover. -->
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
            <dl class="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-[13.5px]">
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
           page still renders from its member articles (CLAUDE.md 7.3). -->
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
            <section class="section-bar pt-3">
              <h2 class="section-tag mb-4">
                {{ $t('story.sharedFacts') }}
              </h2>
              <p class="prose-serif text-[19px] text-default">
                {{ story.synthesis.shared_facts }}
              </p>
            </section>
            <StoryInsight
              :insight="story.synthesis.insight ?? ''"
              :outlets="outlets"
              :article-urls="articleUrls"
            />
          </template>
        </div>

        <!-- The facts beside the text. On a tablet the two halves sit side by
             side beneath the text; in the wide layout they stack in the side
             column. -->
        <aside class="grid gap-8 border-t border-default pt-5 text-[13.5px] md:grid-cols-2 lg:grid-cols-1 lg:border-t-0 lg:border-l lg:pl-8 lg:pt-0">
          <dl class="grid grid-cols-[auto_1fr] content-start gap-x-4 gap-y-1.5">
            <template v-if="first && last">
              <dt class="text-muted">
                {{ $t('story.period') }}
              </dt>
              <dd class="text-default tabular-nums">
                {{ period }}
              </dd>
            </template>
            <template v-if="first">
              <dt class="text-muted">
                {{ $t('story.firstReporter') }}
              </dt>
              <dd class="text-default">
                {{ first.outlet }}
              </dd>
            </template>
            <dt class="text-muted">
              {{ $t('story.opinion') }}
            </dt>
            <dd class="text-default">
              {{ $t('story.ofArticles', { n: opinionCount, total: members.length }) }}
            </dd>
            <dt class="text-muted">
              {{ $t('story.paywalled') }}
            </dt>
            <dd class="text-default">
              {{ $t('story.ofArticles', { n: paywalledCount, total: members.length }) }}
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
                <template v-if="story.synthesis?.blind_spots">
                  {{ story.synthesis.blind_spots }}
                </template>
              </p>
            </div>

            <p class="mt-5 text-xs text-muted">
              {{ $t('story.noVerdict') }}
              <ULink
                :to="localePath('/methodik')"
                class="underline decoration-[var(--color-hairline)] underline-offset-2 hover:decoration-current"
              >{{ $t('story.howWeMeasure') }}</ULink>
            </p>
          </div>
        </aside>
      </div>

      <SourceGroups
        :sources="story.sources ?? []"
        :commentary="story.commentary ?? []"
        :synthesis="story.synthesis"
        :outlets="outlets"
        :flags="flags"
      />

      <p class="mt-10">
        <NuxtLink
          :to="localePath('/')"
          class="text-sm text-muted hover:text-default"
        >← {{ $t('nav.feed') }}</NuxtLink>
      </p>
    </template>
  </div>
</template>
