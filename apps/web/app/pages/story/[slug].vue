<script setup lang="ts">
import { getStoryQuery } from '~/client/@pinia/colada.gen'

const route = useRoute()
const { t, locale } = useI18n()
const localePath = useLocalePath()
const slug = computed(() => String(route.params.slug))

const { data: story, isLoading, error } = useQuery(
  () => getStoryQuery({ path: { slug: slug.value }, query: { lang: locale.value } })
)

/**
 * A story shared into a chat should arrive as a card, not a bare link — and for
 * a product whose distribution is word of mouth in three language regions, the
 * preview *is* the pitch. Only `og:url` and `og:locale` were emitted before, so
 * every share rendered as a naked URL.
 *
 * `og:type` is `article` rather than `website`, but note what it is not: we do
 * not emit `article:author` or `article:publisher`, because the article is not
 * ours and the synthesis is not journalism attributable to a byline. The image
 * is the publisher's own nominated preview, the same one the page shows and
 * under the same rule — hotlinked, never rehosted.
 */
useSeoMeta({
  title: () => story.value?.title ?? t('common.loading'),
  description: () => story.value?.synthesis?.shared_facts ?? t('site.description'),
  ogType: 'article',
  ogTitle: () => story.value?.title ?? t('site.name'),
  ogDescription: () => story.value?.synthesis?.shared_facts ?? t('site.description'),
  ogImage: () => story.value?.preview_image_url ?? undefined,
  ogSiteName: () => t('site.name'),
  // `summary_large_image` only when there is an image to be large about;
  // otherwise the card renders a big empty frame.
  twitterCard: () => (story.value?.preview_image_url ? 'summary_large_image' : 'summary'),
  twitterTitle: () => story.value?.title ?? t('site.name'),
  twitterDescription: () => story.value?.synthesis?.shared_facts ?? t('site.description'),
  twitterImage: () => story.value?.preview_image_url ?? undefined
})

// Structured data: a CollectionPage whose members are the publishers' articles,
// never a NewsArticle of ours. See the composable for why the type matters.
const requestUrl = useRequestURL()
useStoryJsonLd(story, computed(() => requestUrl.origin))

/**
 * Open the connection to the publisher's image CDN before the parser reaches
 * the <img>.
 *
 * Only the hero's own origin. The page also pulls favicons from nine different
 * hosts, and preconnecting to all of them would spend the browser's connection
 * budget on 16-pixel icons at the expense of the largest element on the page.
 */
const heroOrigin = computed(() => {
  const url = story.value?.preview_image_url
  if (!url) return null
  try {
    return new URL(url).origin
  } catch {
    return null
  }
})
useHead(() => ({
  link: heroOrigin.value
    ? [{ rel: 'preconnect', href: heroOrigin.value, crossorigin: '' as const }]
    : []
}))

const outlets = computed(() => story.value?.outlets ?? [])
const age = computed(() => relativeAge(story.value?.first_published_at, locale.value))

/** Facts about who covered this, in the same order as on the feed tiles. */
const BADGES = ['for_the_left', 'for_the_right', 'contested', 'all_languages', 'public_only']
const badges = computed(() =>
  BADGES.filter(flag => (story.value?.coverage?.flags ?? []).includes(flag))
)

/**
 * Two bubbles, not two tabs for "our take" versus "their words".
 *
 * The previous design split unbubble's framing paragraphs from the source
 * list into separate tabs, so a reader had to hold one open in their head
 * while checking the other to see whether a framing matched its source. Each
 * card now carries both for the same outlet (BubbleCard), and the tabs are the
 * two lenses over that one set of cards instead: the political bubble
 * (left/centre/right) and the language bubble (de/fr/it) -- the dimension no
 * competitor offers at all (CLAUDE.md 1.1). Grouping is independent of the
 * synthesis existing (it comes from `outlet.lean` and `outlet.language`), so
 * both bubbles render even while a synthesis is still pending; cards then
 * simply carry no "Unsere Einordnung" section yet.
 */
const tabs = computed(() => [
  {
    label: t('story.politicalBubble'),
    slot: 'position' as const,
    badge: story.value?.sources?.length ?? 0
  },
  {
    label: t('story.languageBubble'),
    slot: 'region' as const,
    badge: story.value?.sources?.length ?? 0
  }
])
</script>

<template>
  <UContainer class="max-w-6xl py-8">
    <div
      v-if="isLoading"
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
      <header class="space-y-4 pb-8">
        <!-- The lead article's own image, same as the feed tile this page was
             opened from -- it was missing here, which made the page look
             unfinished right where a reader arrives. Never a stock photo: an
             outlet that nominated none simply gets the branded fallback. -->
        <PreviewImage
          :src="story.preview_image_url"
          :alt="story.title"
          ratio="banner"
          priority
          rounded="rounded-2xl"
          fit="contain"
        />

        <div class="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
          <UTooltip :text="$t('story.syndicationHint')">
            <span class="eyebrow underline decoration-dotted">
              {{ $t('story.counts', {
                articles: $t('story.articleCount', { n: story.article_count }, story.article_count),
                newsrooms: $t('story.newsroomCount', { n: story.newsroom_count }, story.newsroom_count)
              }) }}
            </span>
          </UTooltip>
          <span
            v-if="age"
            class="text-muted tabular-nums"
          >{{ age }}</span>
        </div>

        <!-- The neutral, generated headline, not any one outlet's. The member
             headlines stay in their own voices further down the page. -->
        <h1 class="headline text-3xl leading-tight sm:text-4xl">
          {{ story.title }}
        </h1>

        <div
          v-if="badges.length"
          class="flex flex-wrap gap-1"
        >
          <UTooltip
            v-for="flag in badges"
            :key="flag"
            :text="$t(`tag.${flag}Hint`)"
          >
            <UBadge
              variant="soft"
              size="sm"
              class="rounded-full"
            >
              {{ $t(`tag.${flag}`) }}
            </UBadge>
          </UTooltip>
        </div>

        <!-- On a narrow screen the sidebar sits below the whole article, so the
             coverage shape is repeated here where it is the first thing seen.
             On desktop the sidebar has it and this would be redundant. -->
        <div class="max-w-sm lg:hidden">
          <CoverageBar :coverage="story.coverage" />
        </div>
      </header>

      <!-- Image, headline and the lead text run the full width: they are what
           a reader arriving here reads first, and squeezing them into two
           thirds to keep the coverage sidebar alongside made the opening of
           the page narrower than the article list below it. The sidebar joins
           at the bubbles, where a reader is comparing rather than reading. -->
      <div class="space-y-8 pb-8">
        <!-- A story page never depends on the hardest model call succeeding:
             with no approved synthesis in this language the page still renders
             from its member articles (CLAUDE.md 7.3). -->
        <UAlert
          v-if="!story.synthesis"
          color="neutral"
          variant="subtle"
          icon="i-lucide-clock"
          :title="$t('story.synthesisPending')"
          :description="$t('story.synthesisPendingHint')"
        />
        <template v-else>
          <!-- Abstract first, then the insight. A reader who has read none of
               the articles needs to know what happened before being told who
               framed it how; leading with the analysis put the interpretation
               ahead of the facts it interprets. -->
          <StoryOverview :synthesis="story.synthesis" />
          <StoryInsight
            :insight="story.synthesis.insight ?? ''"
            :outlets="outlets"
          />
        </template>
      </div>

      <!-- Coverage summary above, source selection full width below.
           The selection used to share the row with a 20rem sidebar, which was
           fine for three columns and is not for five: the political lens now
           runs very left / left / centre / right / very right (CLAUDE.md 1.4),
           and five columns inside two thirds of the page leaves each one too
           narrow to read a headline in. -->
      <div class="space-y-8">
        <div class="border-t border-default pt-6">
          <CoverageDetails
            :coverage="story.coverage"
            :outlets="outlets"
          />
        </div>

        <main class="min-w-0 space-y-8">
          <UTabs
            :items="tabs"
            variant="pill"
            size="lg"
            :ui="{ list: 'bg-[var(--color-pine-50)]', trigger: 'grow font-semibold' }"
            class="gap-5"
          >
            <template #position>
              <BubbleColumns
                lens="position"
                :sources="story.sources ?? []"
                :commentary="story.commentary ?? []"
                :synthesis="story.synthesis"
                :outlets="outlets"
              />
            </template>
            <template #region>
              <BubbleColumns
                lens="region"
                :sources="story.sources ?? []"
                :commentary="story.commentary ?? []"
                :synthesis="story.synthesis"
                :outlets="outlets"
              />
            </template>
          </UTabs>
        </main>
      </div>

      <UButton
        variant="link"
        color="neutral"
        :to="localePath('/')"
        icon="i-lucide-arrow-left"
        class="mt-10"
      >
        {{ $t('nav.feed') }}
      </UButton>
    </template>
  </UContainer>
</template>
