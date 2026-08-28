<script setup lang="ts">
import { homeQuery } from '~/client/@pinia/colada.gen'

/**
 * The front page. Structured like a newspaper, but ranked by *coverage* rather
 * than by editorial judgement — every section answers a factual question the
 * data can settle.
 *
 * The sections that rest on fög ratings say how many newsrooms they rest on.
 * Language region and public-versus-private are complete for every outlet;
 * left-right is not, because fög measured no Italian-language title.
 */
const { t, te, locale } = useI18n()
const localePath = useLocalePath()

const { data, isLoading, error, refresh } = useQuery(
  () => homeQuery({ query: { lang: locale.value, per_section: 12 } })
)

useSeoMeta({
  title: () => t('feed.title'),
  description: () => t('site.description')
})

/** A hero image is shown when the publisher nominated one, and the panel is
 * one full-width column when they did not -- rather than half of it rendering
 * the branded fallback, which read as a broken page. */
const showLeadImage = computed(() => Boolean(data.value?.lead?.preview_image_url))

/**
 * API section keys are snake_case; i18n keys are camelCase and predate them.
 * Mapped rather than renamed on either side: the API key is a stable contract
 * and the i18n keys are already translated in three files.
 */
const I18N_KEY: Record<string, string> = {
  for_the_left: 'forTheLeft',
  for_the_right: 'forTheRight',
  most_contested: 'mostContested',
  all_three_languages: 'allThree',
  public_only: 'publicOnly',
  region_de: 'regionDe',
  region_fr: 'regionFr',
  region_it: 'regionIt',
  unique_perspective: 'uniquePerspective',
  top: 'breaking',
  latest: 'latest'
}

function sectionKey(key: string): string {
  return I18N_KEY[key] ?? key
}

/**
 * Only the sections whose heading makes a claim get a hint under it. A hint on
 * "Neueste" would be filler; a hint on "the left is not covering this" is where
 * the basis for the claim is stated.
 */
const WITH_HINT = new Set([
  'unique_perspective',
  'for_the_left',
  'for_the_right',
  'most_contested',
  'all_three_languages',
  'public_only',
  'region_de',
  'region_fr',
  'region_it'
])

function hintFor(key: string): string | undefined {
  if (!WITH_HINT.has(key)) return undefined
  const candidate = `home.${sectionKey(key)}Hint`
  return te(candidate) ? t(candidate) : undefined
}

/**
 * Sections grouped into rows, so the two blind spots can render as one
 * two-column block while everything else stays full width.
 *
 * Paired here rather than in the API: which sections share a row is a layout
 * decision, and the payload deliberately stays a flat list so a new section does
 * not need a server change to appear.
 */
const PAIRED = ['for_the_left', 'for_the_right'] as const

const sectionRows = computed(() => {
  const sections = data.value?.sections ?? []
  const rows: { key: string, pair: boolean, sections: typeof sections }[] = []
  let paired = false
  for (const section of sections) {
    if ((PAIRED as readonly string[]).includes(section.key)) {
      if (paired) continue
      // Both, in the order PAIRED declares, so "left" is on the left whatever
      // order the API happened to send them in.
      const both = PAIRED
        .map(key => sections.find(s => s.key === key))
        .filter((s): s is NonNullable<typeof s> => Boolean(s))
      // A single blind-spot row is not a comparison, so it renders full width
      // rather than as one lonely column beside a gap.
      rows.push({ key: 'blind-spots', pair: both.length === 2, sections: both })
      paired = true
      continue
    }
    rows.push({ key: section.key, pair: false, sections: [section] })
  }
  return rows
})

/** Classes with something in them, in a fixed order so the row is stable. */
const BALANCE_ORDER = ['all_sides', 'left_lean', 'right_lean', 'left_only', 'right_only', 'centre_only', 'unrated'] as const

const balanceRows = computed(() =>
  BALANCE_ORDER
    .map(key => ({ key, count: data.value?.balance?.[key] ?? 0 }))
    .filter(row => row.count > 0)
)
</script>

<template>
  <div>
    <UContainer class="py-8 space-y-14">
      <UAlert
        v-if="error"
        color="error"
        variant="subtle"
        :title="$t('common.error')"
        :actions="[{ label: $t('common.retry'), onClick: () => refresh() }]"
      />

      <div
        v-else-if="isLoading"
        class="space-y-8"
      >
        <USkeleton class="h-56 w-full" />
        <div class="grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
          <USkeleton
            v-for="n in 4"
            :key="n"
            class="h-28 w-full"
          />
        </div>
      </div>

      <template v-else-if="data">
        <!-- Hero: split panel when the lead has a publisher-nominated image,
             one full-width column when it does not.
             It was unconditionally split first, which left half the hero
             showing the branded fallback wordmark on every image-less lead and
             read as a broken page. Making it conditional keeps the image where
             it belongs when there is one, and simply omits the half when there
             is not -- rather than filling it with a placeholder. -->
        <section
          v-if="data.lead"
          class="grid overflow-hidden rounded-2xl bg-pine-900 text-white"
          :class="showLeadImage ? 'md:grid-cols-2' : ''"
        >
          <div
            class="flex flex-col justify-center gap-5 p-7 sm:p-10"
            :class="showLeadImage ? 'order-2 md:order-1' : ''"
          >
            <div class="space-y-1">
              <p class="eyebrow text-white/50">
                {{ $t('home.lead') }}
              </p>
              <p class="text-xs text-white/50">
                {{ $t('home.leadHint') }}
              </p>
            </div>
            <NuxtLink
              :to="localePath(`/story/${data.lead.slug}`)"
              class="group block"
            >
              <h1 class="headline text-2xl sm:text-3xl lg:text-4xl group-hover:underline decoration-2 underline-offset-4">
                {{ data.lead.title }}
              </h1>
            </NuxtLink>
            <p
              v-if="data.lead.summary"
              class="max-w-3xl text-sm leading-relaxed text-white/75 line-clamp-3"
            >
              {{ data.lead.summary }}
            </p>
            <div class="flex flex-wrap items-end gap-4">
              <div class="max-w-sm flex-1 [&_p]:text-white/60">
                <CoverageBar :coverage="data.lead.coverage" />
              </div>
              <RegionMap
                :by-language="data.lead.coverage?.by_language"
                :tracked="data.lead.coverage?.newsrooms_tracked"
                :size="68"
                on-dark
              />
            </div>
            <UButton
              :to="localePath(`/story/${data.lead.slug}`)"
              class="self-start rounded-full"
              color="neutral"
              variant="solid"
              trailing-icon="i-lucide-arrow-right"
            >
              {{ $t('story.perspectives') }}
            </UButton>
          </div>

          <NuxtLink
            v-if="showLeadImage"
            :to="localePath(`/story/${data.lead.slug}`)"
            class="order-1 min-h-56 md:order-2 md:min-h-0"
          >
            <PreviewImage
              :src="data.lead.preview_image_url"
              :alt="data.lead.title"
              rounded="rounded-none"
              class="h-full !aspect-auto"
            />
          </NuxtLink>
        </section>

        <!-- One loop, because the API returns a uniform list. It used to be a
             hand-written block per section, each knowing its own field name,
             shape and layout -- so adding a section meant editing three files
             and the ordering existed in two places that could disagree. -->
        <template
          v-for="row in sectionRows"
          :key="row.key"
        >
          <!-- The two blind spots sit level with each other, left on the left.
               Stacked pages apart they are two lists; side by side they are the
               comparison this product exists to make, and a reader can see at a
               glance which side is missing more. -->
          <div
            v-if="row.pair"
            class="grid items-start gap-10 lg:grid-cols-2"
          >
            <HomeSection
              v-for="section in row.sections"
              :key="section.key"
              :title="$t(`home.${sectionKey(section.key)}`)"
              :hint="hintFor(section.key)"
              :stories="section.stories ?? []"
              :rated-newsrooms="section.rated_newsrooms"
              layout="list"
              :total="section.total"
            />
          </div>
          <HomeSection
            v-else
            :title="$t(`home.${sectionKey(row.sections[0]!.key)}`)"
            :hint="hintFor(row.sections[0]!.key)"
            :stories="row.sections[0]!.stories ?? []"
            :rated-newsrooms="row.sections[0]!.rated_newsrooms"
            :layout="row.sections[0]!.layout ?? 'carousel'"
            :total="row.sections[0]!.total"
          />
        </template>

        <!-- What the page is showing, by whose coverage it is. Stated because
             the reason the selection round-robins across these classes is a
             claim about this product's integrity, and a number a reader can
             check is worth more than a promise on the methodology page. -->
        <section
          v-if="balanceRows.length"
          class="rounded-xl border border-default bg-[var(--color-pine-50)] p-4"
        >
          <p class="eyebrow mb-2">
            {{ $t('home.balance') }}
          </p>
          <dl class="flex flex-wrap gap-x-6 gap-y-1 text-sm">
            <div
              v-for="row in balanceRows"
              :key="row.key"
              class="flex items-baseline gap-1.5"
            >
              <dt class="text-muted">
                {{ $t(`balance.${row.key}`) }}
              </dt>
              <dd class="font-semibold tabular-nums">
                {{ row.count }}
              </dd>
            </div>
          </dl>
        </section>
      </template>
    </UContainer>
  </div>
</template>
