<script setup lang="ts">
import {
  archiveFormat, dayFromParams, dayPath, isoDay, monthPath, parseIsoDay, standalone, ARCHIVE_PATH,
  type CalendarDay
} from '#shared/domain/archive'
import { cardResolver } from '#shared/domain/story'
import { getArchiveDayQuery, listOutletsQuery } from '~/client/@pinia/colada.gen'

/**
 * One day of the archive: every story that began on it, in the order it
 * began, so the page reads top to bottom as the day happened.
 *
 * An index, not a second front page: each row is the story's headline, the
 * time the first newsroom reported it and the same two instruments the front
 * page draws, and nothing a reader would stop at instead of opening the story.
 * No abstracts and no pictures.
 *
 * The API decides which stories belong to the day (`unbubble_api.archive`)
 * and answers 404 for a day without any, a future day included; an address
 * that is not exactly `YYYY/MM/DD`, or names a day that does not exist, is a
 * 404 before the API is asked.
 */
definePageMeta({
  validate: route => dayFromParams(route.params.year, route.params.month, route.params.day) !== null
})

const route = useRoute()
const { t, locale } = useI18n()
const localePath = useLocalePath()
const origin = useSiteOrigin()

const day = computed<CalendarDay>(() => dayFromParams(route.params.year, route.params.month, route.params.day)!)

const { data, error, refresh } = useQuery(
  () => transportIndependentQuery(
    getArchiveDayQuery({ path: { date: isoDay(day.value) }, query: { lang: locale.value } })
  )
)
useNotFound(error, refresh, 'Archive day not found')

// The cards name their outlets by slug; the dots are drawn from the full
// list, the same one the outlet index reads.
const { data: outlets } = useQuery(() => transportIndependentQuery(listOutletsQuery()))
const stories = computed(() => (data.value?.items ?? []).map(cardResolver(outlets.value)))

const format = computed(() => archiveFormat(locale.value))
const title = computed(() => standalone(format.value.full(day.value)))

/** «69 Storys. In der Reihenfolge, …», or for a day with one story just «1 Story.» */
const lede = computed(() => {
  const n = data.value?.items.length ?? 0
  return t('archive.dayLede', { n: format.value.number(n) }, n)
})

const breadcrumb = computed(() => [
  { label: t('archive.title'), to: localePath(ARCHIVE_PATH) },
  { label: standalone(format.value.monthYear(day.value)), to: localePath(monthPath(day.value)) },
  { label: format.value.dayOfMonth(day.value) }
])

/** A neighbouring day by name, with its year only when it is not this day's. */
function step(date: string | null | undefined) {
  const other = date ? parseIsoDay(date) : null
  if (!other) return null
  const f = format.value
  const label = other.year === day.value.year ? f.weekdayDayMonth(other) : f.full(other)
  return { label: standalone(label), to: localePath(dayPath(other)) }
}
const previous = computed(() => step(data.value?.previous_date))
const next = computed(() => step(data.value?.next_date))

function clock(at: string | null | undefined) {
  return at ? { label: format.value.clock(at), datetime: at } : undefined
}

usePageHead({ data, error, refresh }, (value) => {
  const f = archiveFormat(locale.value)
  const date = parseIsoDay(value.date) ?? day.value
  const name = f.date(date)
  const pageTitle = t('archive.dayTitle', { date: name })
  const description = t('archive.dayDescription', { n: f.number(value.items.length), date: f.full(date) }, value.items.length)
  return {
    seo: { title: pageTitle, description, ogTitle: pageTitle, ogDescription: description },
    jsonLd: breadcrumbJsonLd([
      { name: t('archive.title'), url: `${origin}/${locale.value}${ARCHIVE_PATH}` },
      { name: standalone(f.monthYear(date)), url: `${origin}/${locale.value}${monthPath(date)}` },
      { name, url: `${origin}/${locale.value}${dayPath(date)}` }
    ])
  }
})

/** As on the front page: rows below the first screen hydrate as they near it. */
const BELOW_THE_FOLD = { rootMargin: '600px 0px' }
</script>

<template>
  <div class="py-8">
    <template v-if="data">
      <header class="max-w-[720px] space-y-3">
        <ArchiveBreadcrumb :items="breadcrumb" />
        <h1 class="headline text-3xl sm:text-4xl">
          {{ title }}
        </h1>
        <p class="text-read text-muted">
          {{ lede }}
        </p>
      </header>

      <ArchivePager
        class="section-rule mt-8 pt-4"
        :previous="previous"
        :next="next"
        :previous-label="$t('archive.previousDay')"
        :next-label="$t('archive.nextDay')"
      />

      <ol class="mt-4 divide-y divide-default border-y border-default">
        <li
          v-for="(story, index) in stories"
          :key="story.id"
          class="py-4"
        >
          <StoryTile
            v-if="index < 8"
            :story="story"
            variant="row"
            :clock="clock(story.first_published_at)"
            no-summary
          />
          <LazyStoryTile
            v-else
            :hydrate-on-visible="BELOW_THE_FOLD"
            :story="story"
            variant="row"
            :clock="clock(story.first_published_at)"
            no-summary
          />
        </li>
      </ol>

      <ArchivePager
        class="mt-6"
        :previous="previous"
        :next="next"
        :previous-label="$t('archive.previousDay')"
        :next-label="$t('archive.nextDay')"
      />
    </template>

    <div
      v-else-if="!error"
      class="space-y-4"
    >
      <USkeleton class="h-10 w-1/2" />
      <USkeleton
        v-for="n in 6"
        :key="n"
        class="h-14 w-full"
      />
    </div>

    <UAlert
      v-else
      color="error"
      variant="subtle"
      :title="$t('common.error')"
      :actions="[{ label: $t('common.retry'), onClick: () => refresh() }]"
    />
  </div>
</template>
