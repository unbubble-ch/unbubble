<script setup lang="ts">
import {
  archiveFormat, archiveMonths, dayPath, findMonth, monthFromParams, monthPath, neighbourMonths,
  parseIsoDay, standalone, ARCHIVE_PATH, type ArchiveMonth, type CalendarMonth
} from '#shared/domain/archive'
import type { ArchiveDay } from '~/client'
import { listArchiveDaysQuery } from '~/client/@pinia/colada.gen'

/**
 * One month of the archive: its calendar, then the same days as a list.
 *
 * The list is not a repeat for its own sake. Without the grid the page must
 * still say which days have stories, and a crawler follows a text link more
 * readily than a number in a table cell.
 *
 * Read from the archive's full list of days rather than the month alone, so
 * the step to the nearest earlier and later month with stories comes from the
 * same answer, and the overview and this page share one cached query. A month
 * without stories, and any address that is not exactly `YYYY/MM`, is a 404.
 */
definePageMeta({
  validate: route => monthFromParams(route.params.year, route.params.month) !== null
})

const route = useRoute()
const { t, locale } = useI18n()
const localePath = useLocalePath()
const origin = useSiteOrigin()

const wanted = computed<CalendarMonth>(() => monthFromParams(route.params.year, route.params.month)!)

const { data: days, error: daysError, refresh } = useQuery(
  () => transportIndependentQuery(listArchiveDaysQuery())
)

interface MonthPage {
  month: ArchiveMonth<ArchiveDay>
  previous: CalendarMonth | null
  next: CalendarMonth | null
}

/** The month with its neighbours, or null until the days arrive and when it has none. */
const page = computed<MonthPage | null>(() => {
  if (!days.value) return null
  const months = archiveMonths(days.value)
  const month = findMonth(months, wanted.value)
  return month ? { month, ...neighbourMonths(months, month) } : null
})

/** The list's own failure, or a 404 once it has answered without this month. */
const error = computed(() => daysError.value ?? (days.value && !page.value ? { statusCode: 404 } : null))
useNotFound(error, refresh, 'Archive month not found')

const format = computed(() => archiveFormat(locale.value))
const title = computed(() => standalone(format.value.monthYear(wanted.value)))

function countLine(month: ArchiveMonth): string {
  const f = format.value
  return `${t('home.storyCount', { n: f.number(month.storyCount) }, month.storyCount)} ${t('archive.onDays', { n: f.number(month.days.length) }, month.days.length)}`
}

const breadcrumb = computed(() => [
  { label: t('archive.title'), to: localePath(ARCHIVE_PATH) },
  { label: title.value }
])

function step(month: CalendarMonth | null) {
  return month ? { label: standalone(format.value.monthYear(month)), to: localePath(monthPath(month)) } : null
}

usePageHead({ data: page, error, refresh }, (value) => {
  const f = archiveFormat(locale.value)
  const name = standalone(f.monthYear(value.month))
  const pageTitle = t('archive.monthTitle', { month: name })
  const description = t('archive.monthDescription', { count: countLine(value.month), month: f.monthYear(value.month) }, value.month.storyCount)
  return {
    seo: { title: pageTitle, description, ogTitle: pageTitle, ogDescription: description },
    jsonLd: breadcrumbJsonLd([
      { name: t('archive.title'), url: `${origin}/${locale.value}${ARCHIVE_PATH}` },
      { name, url: `${origin}/${locale.value}${monthPath(value.month)}` }
    ])
  }
})
</script>

<template>
  <div class="py-8">
    <template v-if="page">
      <header class="max-w-[720px] space-y-3">
        <ArchiveBreadcrumb :items="breadcrumb" />
        <h1 class="headline text-3xl sm:text-4xl">
          {{ title }}
        </h1>
        <p class="text-read text-muted">
          {{ countLine(page.month) }}
        </p>
      </header>

      <!-- One rule and one pager over both halves. From lg up the list of
           days stands beside the calendar, so the page uses its width and
           both are on the first screen; the calendar stays in view while a
           long month's list scrolls past it. Below lg they stack. -->
      <section class="section-rule mt-8 max-w-[640px] pt-5 lg:max-w-none">
        <ArchivePager
          :previous="step(page.previous)"
          :next="step(page.next)"
          :previous-label="$t('archive.previousMonth')"
          :next-label="$t('archive.nextMonth')"
        />
        <div class="mt-6 grid gap-12 lg:grid-cols-[minmax(0,640px)_minmax(0,1fr)] lg:items-start lg:gap-14">
          <div class="lg:sticky lg:top-6">
            <ArchiveCalendar
              :month="page.month"
              :days="page.month.days"
              size="lg"
            />
          </div>

          <!-- Its own rule only when stacked; beside the calendar the rule above
               already heads both. Utilities, because `.section-rule` sits
               outside Tailwind's layers and a breakpoint cannot undo it. -->
          <section class="border-t border-rule-strong pt-3 lg:border-t-0 lg:pt-0">
            <h2 class="eyebrow">
              {{ $t('archive.days') }}
            </h2>
            <ol class="mt-3 divide-y divide-default border-y border-default lg:mt-[0.4rem]">
              <li
                v-for="day in page.month.days"
                :key="day.date"
              >
                <NuxtLink
                  :to="localePath(dayPath(parseIsoDay(day.date)!))"
                  class="group flex items-baseline justify-between gap-4 py-2.5 text-note"
                >
                  <span class="font-semibold group-hover:underline underline-offset-3">
                    {{ standalone(format.weekdayDayMonth(parseIsoDay(day.date)!)) }}
                  </span>
                  <span class="shrink-0 tabular-nums text-muted">
                    {{ $t('home.storyCount', { n: format.number(day.story_count) }, day.story_count) }}
                  </span>
                </NuxtLink>
              </li>
            </ol>
          </section>
        </div>
      </section>
    </template>

    <div
      v-else-if="!error"
      class="space-y-4"
    >
      <USkeleton class="h-10 w-1/2" />
      <USkeleton class="h-80 w-full max-w-[640px]" />
    </div>

    <UAlert
      v-else-if="daysError"
      color="error"
      variant="subtle"
      :title="$t('common.error')"
      :actions="[{ label: $t('common.retry'), onClick: () => refresh() }]"
    />
  </div>
</template>
