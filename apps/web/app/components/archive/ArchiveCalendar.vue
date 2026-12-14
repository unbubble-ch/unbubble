<script setup lang="ts">
import { archiveFormat, dayPath, monthGrid, parseIsoDay, type CalendarMonth, type DayCount } from '#shared/domain/archive'

/**
 * One month of the archive as a calendar: whole weeks, Monday first, the way a
 * Swiss wall calendar reads.
 *
 * A day on which stories began is a link to that day, its date in ink and the
 * number of stories beneath it; a day without any is printed lighter and is
 * not a link, so the grid shows at a glance where the archive has something.
 * The lighter figure is the calendar's own convention for a date with nothing
 * behind it, not the site's grey for a story already read: that grey is only
 * ever on a headline, and a date here is never one.
 *
 * A table, because a calendar is one: the weekday heads are column headers a
 * screen reader can announce with each day.
 */
const props = defineProps<{
  month: CalendarMonth
  /** The month's days with stories, in any order. */
  days: readonly DayCount[]
  /** 'sm' in the archive's overview, 'lg' on the month's own page. */
  size?: 'sm' | 'lg'
}>()

const { t, locale } = useI18n()
const localePath = useLocalePath()

const format = computed(() => archiveFormat(locale.value))
const weeks = computed(() =>
  monthGrid(props.month, new Map(props.days.map(day => [day.date, day.story_count])))
)
const large = computed(() => props.size === 'lg')

function label(date: string, count: number): string {
  const day = parseIsoDay(date)!
  return t('archive.dayLink', {
    date: format.value.dayMonth(day),
    count: t('home.storyCount', { n: format.value.number(count) }, count)
  })
}
</script>

<template>
  <table class="w-full table-fixed border-collapse">
    <caption class="sr-only">
      {{ $t('archive.calendar', { month: format.monthYear(month) }) }}
    </caption>
    <thead>
      <tr class="border-b border-default">
        <th
          v-for="weekday in format.weekdays"
          :key="weekday.long"
          scope="col"
          :abbr="weekday.long"
          class="pb-1.5 text-center font-semibold text-muted"
          :class="large ? 'text-meta' : 'text-micro'"
        >
          <abbr
            :title="weekday.long"
            class="no-underline"
          >{{ weekday.short }}</abbr>
        </th>
      </tr>
    </thead>
    <tbody>
      <tr
        v-for="(week, index) in weeks"
        :key="index"
      >
        <td
          v-for="(cell, column) in week"
          :key="cell?.date ?? `blank-${index}-${column}`"
          class="p-0.5 text-center"
        >
          <NuxtLink
            v-if="cell && cell.count"
            :to="localePath(dayPath(parseIsoDay(cell.date)!))"
            :prefetch="false"
            :aria-label="label(cell.date, cell.count)"
            class="flex flex-col items-center justify-center gap-1 leading-none transition-colors
                   hover:bg-ink-100 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ink-950"
            :class="large ? 'h-16' : 'h-11'"
          >
            <span
              class="font-semibold tabular-nums text-default"
              :class="large ? 'text-read' : 'text-note'"
            >{{ cell.day }}</span>
            <span
              class="tabular-nums text-muted"
              :class="large ? 'text-meta' : 'text-micro'"
            >{{ format.number(cell.count) }}</span>
          </NuxtLink>
          <span
            v-else-if="cell"
            class="flex flex-col items-center justify-center gap-1 leading-none text-dimmed"
            :class="large ? 'h-16' : 'h-11'"
          >
            <span
              class="tabular-nums"
              :class="large ? 'text-read' : 'text-note'"
            >{{ cell.day }}</span>
            <!-- Holds the count's line, so a day's figure sits at the same
                 height whether or not there is a count beneath it. -->
            <span
              aria-hidden="true"
              class="invisible"
              :class="large ? 'text-meta' : 'text-micro'"
            >0</span>
          </span>
        </td>
      </tr>
    </tbody>
  </table>
</template>
