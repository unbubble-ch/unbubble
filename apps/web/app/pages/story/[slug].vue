<script setup lang="ts">
import { getStoryQuery } from '~/client/@pinia/colada.gen'

const route = useRoute()
const { t, locale } = useI18n()
const localePath = useLocalePath()
const slug = computed(() => String(route.params.slug))
const config = useRuntimeConfig()
const feedback = ref('')
const feedbackState = ref<'idle' | 'sending' | 'sent' | 'error'>('idle')
async function sendFeedback() {
  const synthesis = story.value?.synthesis
  if (!synthesis) return
  feedbackState.value = 'sending'
  try {
    await $fetch(`${config.public.apiBase}/stories/${encodeURIComponent(slug.value)}/feedback`, {
      method: 'POST',
      headers: { 'X-Alpha-Feedback': '1' },
      body: { language: synthesis.language, version: synthesis.version, note: feedback.value }
    })
    feedbackState.value = 'sent'
    feedback.value = ''
  } catch {
    feedbackState.value = 'error'
  }
}
watch(slug, () => {
  feedback.value = ''
  feedbackState.value = 'idle'
})

const { data: story, isLoading, error } = useQuery(
  () => getStoryQuery({ path: { slug: slug.value }, query: { lang: locale.value } })
)

/**
 * A story shared into a chat should arrive as a card, not a bare link — and for
 * a product whose distribution is word of mouth in three language regions, the
 * preview *is* the pitch.
 *
 * `og:type` is `article` rather than `website`, but note what it is not: we do
 * not emit `article:author` or `article:publisher`, because the article is not
 * ours and the synthesis is not journalism attributable to a byline. The image
 * is the publisher's own nominated preview, hotlinked, never rehosted.
 */
useSeoMeta({
  title: () => story.value?.title ?? t('common.loading'),
  description: () => story.value?.synthesis?.shared_facts ?? t('site.description'),
  ogType: 'article',
  ogTitle: () => story.value?.title ?? t('site.name'),
  ogDescription: () => story.value?.synthesis?.shared_facts ?? t('site.description'),
  ogImage: () => story.value?.preview_image_url ?? undefined,
  ogSiteName: () => t('site.name'),
  twitterCard: () => (story.value?.preview_image_url ? 'summary_large_image' : 'summary'),
  twitterTitle: () => story.value?.title ?? t('site.name'),
  twitterDescription: () => story.value?.synthesis?.shared_facts ?? t('site.description'),
  twitterImage: () => story.value?.preview_image_url ?? undefined
})

// Structured data: a CollectionPage whose members are the publishers' articles,
// never a NewsArticle of ours. See the composable for why the type matters.
const requestUrl = useRequestURL()
useStoryJsonLd(story, computed(() => requestUrl.origin))

const outlets = computed(() => story.value?.outlets ?? [])
const age = computed(() => relativeAge(story.value?.first_published_at, locale.value))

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

const regions = computed(() => {
  const counts = story.value?.coverage?.by_language ?? {}
  const totals = story.value?.coverage?.newsrooms_tracked ?? {}
  return (['de', 'fr', 'it'] as const).map(code => ({
    code,
    count: counts[code] ?? 0,
    total: totals[code] ?? 0
  }))
})

const spread = computed(() => {
  const value = story.value?.coverage?.lean_spread
  return value == null ? null : Math.round(value)
})

const { markStory } = useReadMarks()
onMounted(() => markStory(slug.value))
watch(slug, value => markStory(value))

const flags = computed(() => story.value?.coverage?.flags ?? [])
const gapSide = computed(() =>
  flags.value.includes('for_the_left') ? 'left' : flags.value.includes('for_the_right') ? 'right' : null
)
</script>

<template>
  <div class="py-6">
    <form
      v-if="config.public.privateAlpha && story?.synthesis"
      class="mb-6 space-y-2 rounded-lg border p-4"
      @submit.prevent="sendFeedback"
    >
      <label for="alpha-feedback">Private alpha · Feedback</label>
      <textarea
        id="alpha-feedback"
        v-model="feedback"
        class="block w-full rounded border p-2"
        minlength="3"
        maxlength="2000"
        required
        aria-label="Feedback"
      />
      <button
        type="submit"
        class="rounded border px-3 py-1"
        :disabled="feedbackState === 'sending'"
      >
        {{ feedbackState === 'sending' ? '…' : 'Feedback →' }}
      </button>
      <p
        v-if="feedbackState === 'sent'"
        role="status"
      >
        ✓ Feedback
      </p>
      <p
        v-if="feedbackState === 'error'"
        role="alert"
      >
        {{ t('common.error') }}
      </p>
    </form>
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
      <!-- The head: the measured facts in one line, then the neutral, generated
           headline. The member headlines keep their own voices further down. -->
      <header class="max-w-[840px] space-y-3 pb-6">
        <p class="eyebrow">
          {{ $t('story.articleCount', { n: story.article_count }, story.article_count) }}
          · {{ $t('story.newsroomCount', { n: story.newsroom_count }, story.newsroom_count) }}
          <template v-if="first">
            · {{ $t('story.firstBy', { outlet: first.outlet }) }}
          </template>
          <template v-if="age">
            , {{ age }}
          </template>
        </p>
        <h1 class="headline text-3xl sm:text-4xl lg:text-[2.7rem]">
          {{ story.title }}
        </h1>
      </header>

      <!-- The instrument: where the covering newsrooms sit, and which language
           regions they come from. Above the text, because the shape of the
           coverage is what this page adds to the articles it links to. -->
      <section class="grid gap-8 border-y border-ink-950 py-5 md:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] md:gap-12">
        <div>
          <p class="eyebrow flex flex-wrap justify-between gap-x-4">
            <span>{{ $t('spectrum.title') }}</span>
            <span class="font-medium normal-case tracking-normal">{{ $t('spectrum.legend') }}</span>
          </p>
          <div class="mt-4 max-w-[520px]">
            <LeanDots
              :outlets="outlets"
              :flags="flags"
              size="lg"
              labels
            />
          </div>
          <p
            v-if="spread !== null"
            class="mt-3 text-xs text-muted"
          >
            {{ $t('story.spreadShort', { n: spread }) }} {{ $t('story.spreadPoints') }} — {{ $t('story.spreadHint') }}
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
            <section>
              <p class="eyebrow mb-2">
                {{ $t('story.sharedFacts') }}
              </p>
              <p class="prose-serif text-[19px] text-default">
                {{ story.synthesis.shared_facts }}
              </p>
            </section>
            <StoryInsight
              :insight="story.synthesis.insight ?? ''"
              :outlets="outlets"
            />
          </template>
        </div>

        <aside class="border-t border-default pt-5 text-[13.5px] lg:border-t-0 lg:border-l lg:pl-8 lg:pt-0">
          <dl class="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5">
            <template v-if="first">
              <dt class="text-muted">
                {{ $t('story.firstAt') }}
              </dt>
              <dd class="text-default">
                {{ first.outlet }}, {{ clock(first.at) }}
              </dd>
            </template>
            <template v-if="last && last !== first">
              <dt class="text-muted">
                {{ $t('story.lastAt') }}
              </dt>
              <dd class="text-default">
                {{ last.outlet }}, {{ clock(last.at) }}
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

          <!-- What is missing: the one section unique to unbubble, generated
               and validated by the region guardrail, previously never shown.
               The side nobody reported from is stated first, in the marker. -->
          <div
            v-if="gapSide || story.synthesis?.blind_spots"
            class="mt-5 border-t border-default pt-4 text-default"
          >
            <p class="eyebrow mb-2">
              {{ $t('story.blindSpots') }}
            </p>
            <p class="leading-relaxed">
              <mark v-if="gapSide">{{ $t(gapSide === 'left' ? 'spectrum.gapLeft' : 'spectrum.gapRight') }}.</mark>
              <template v-if="story.synthesis?.blind_spots">
                {{ ' ' }}{{ story.synthesis.blind_spots }}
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
