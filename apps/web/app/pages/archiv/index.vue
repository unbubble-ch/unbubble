<script setup lang="ts">
import { archiveFormat, archiveYears, firstDay, monthPath, parseIsoDay, standalone } from '#shared/domain/archive'
import { listArchiveDaysQuery } from '~/client/@pinia/colada.gen'

/**
 * Every day on which a published story began, as a calendar: the newest year
 * first, its months January to December.
 *
 * The front page shows a few dozen stories; this is the path to all of the
 * others, for a reader looking for something past and for a crawler, which
 * weighs a page it reaches by following links above one it is only told
 * about. Archive, month, day, story: every story is three links from here.
 *
 * Grouped by year, then by month. Which day a story belongs to is the API's
 * decision (`unbubble_api.archive`); the page only lays the days out.
 */
const { t, locale } = useI18n()
const localePath = useLocalePath()

const { data: days, isPending, error, refresh } = useQuery(
  () => transportIndependentQuery(listArchiveDaysQuery())
)

const format = computed(() => archiveFormat(locale.value))
const years = computed(() => archiveYears(days.value ?? []))
const total = computed(() => years.value.reduce((sum, year) => sum + year.storyCount, 0))
const first = computed(() => {
  const date = firstDay(days.value ?? [])
  return date ? format.value.date(parseIsoDay(date)!) : null
})

usePageHead({ data: days, error, refresh }, (value) => {
  const count = value.reduce((sum, day) => sum + day.story_count, 0)
  const date = firstDay(value)
  const f = archiveFormat(locale.value)
  const description = date
    ? t('archive.metaDescription', { first: f.date(parseIsoDay(date)!), n: f.number(count) }, count)
    : t('site.description')
  return {
    seo: { title: t('archive.title'), description, ogTitle: t('archive.title'), ogDescription: description }
  }
})
</script>

<template>
  <div class="py-8">
    <header class="max-w-[720px] space-y-3">
      <p class="eyebrow">
        {{ $t('archive.title') }}
      </p>
      <h1 class="headline text-3xl sm:text-4xl">
        {{ $t('archive.heading') }}
      </h1>
      <p
        v-if="first"
        class="text-read text-muted"
      >
        {{ $t('archive.lede', { n: format.number(total), first }, total) }}
      </p>
    </header>

    <div
      v-if="isPending"
      class="mt-8 grid gap-10 sm:grid-cols-2 lg:grid-cols-3"
    >
      <USkeleton
        v-for="n in 3"
        :key="n"
        class="h-72 w-full"
      />
    </div>

    <UAlert
      v-else-if="error"
      class="mt-8"
      color="error"
      variant="subtle"
      :title="$t('common.error')"
      :actions="[{ label: $t('common.retry'), onClick: () => refresh() }]"
    />

    <template v-else>
      <section
        v-for="year in years"
        :key="year.year"
        class="section-bar mt-10 pt-3"
      >
        <header class="flex flex-wrap items-center gap-x-4 gap-y-2 pb-6">
          <h2 class="section-tag tabular-nums">
            {{ year.year }}
          </h2>
          <p class="text-note text-muted">
            {{ $t('home.storyCount', { n: format.number(year.storyCount) }, year.storyCount) }}
          </p>
        </header>
        <div class="grid gap-x-12 gap-y-12 sm:grid-cols-2 lg:grid-cols-3">
          <section
            v-for="month in year.months"
            :key="month.month"
            :aria-label="standalone(format.monthYear(month))"
          >
            <header class="mb-2 flex items-baseline justify-between gap-3">
              <h3 class="text-read font-semibold">
                <NuxtLink
                  :to="localePath(monthPath(month))"
                  class="underline-offset-3 hover:underline"
                >
                  {{ standalone(format.month(month)) }}
                </NuxtLink>
              </h3>
              <p class="text-meta text-muted tabular-nums">
                {{ $t('home.storyCount', { n: format.number(month.storyCount) }, month.storyCount) }}
              </p>
            </header>
            <ArchiveCalendar
              :month="month"
              :days="month.days"
            />
          </section>
        </div>
      </section>
    </template>
  </div>
</template>
