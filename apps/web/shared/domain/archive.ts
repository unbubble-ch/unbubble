/**
 * The archive's calendar, as plain arithmetic on calendar dates.
 *
 * Which day a story belongs to is decided once, by the API
 * (`services/api/src/unbubble_api/archive.py`), and arrives here as a
 * `YYYY-MM-DD` string that already names the Swiss day. Nothing in this file
 * converts an instant into a day. It only lays dates out: which weekday a
 * month starts on, how many days it has, which months and years the days fall
 * into, and which month comes before another one that has stories.
 *
 * Every computation is in UTC on purpose. A calendar date has no time zone,
 * and `Date.UTC` is the one place in JavaScript where a date stays the same
 * date on every host: a server in UTC and a browser in Zurich lay out the same
 * grid, so the page hydrates without a mismatch.
 */
import { swissDateFormat, swissLocale } from './locales'

/** A Swiss calendar day as the API names it. */
export interface CalendarDay {
  year: number
  /** 1 to 12. */
  month: number
  /** 1 to 31. */
  day: number
}

export interface CalendarMonth {
  year: number
  month: number
}

/** The part of an `ArchiveDay` the calendar reads. */
export interface DayCount {
  date: string
  story_count: number
}

const ISO_DAY = /^(\d{4})-(\d{2})-(\d{2})$/

/** Two digits, as every archive address writes a month and a day. */
export function pad2(value: number): string {
  return String(value).padStart(2, '0')
}

export function daysInMonth(year: number, month: number): number {
  // Day 0 of the next month is the last day of this one.
  return new Date(Date.UTC(year, month, 0)).getUTCDate()
}

/** Whether the three numbers name a day that exists: no 30 February, no 31 April. */
export function isRealDay({ year, month, day }: CalendarDay): boolean {
  return Number.isInteger(year) && Number.isInteger(month) && Number.isInteger(day)
    && month >= 1 && month <= 12 && day >= 1 && day <= daysInMonth(year, month)
}

/** `2026-12-10` as numbers, or null for anything that is not a real day in that exact form. */
export function parseIsoDay(value: string): CalendarDay | null {
  const match = ISO_DAY.exec(value)
  if (!match) return null
  const day = { year: Number(match[1]), month: Number(match[2]), day: Number(match[3]) }
  return isRealDay(day) ? day : null
}

export function isoDay({ year, month, day }: CalendarDay): string {
  return `${year}-${pad2(month)}-${pad2(day)}`
}

/**
 * The route parameters of an archive address, read strictly.
 *
 * Exactly four digits for the year and two for the month and the day: the
 * page at `/archiv/2026/12/09` must not answer at `/archiv/2026/12/9` too, or
 * a crawler finds the same page under two addresses. A month or a day that
 * cannot exist is refused here as well, so it is a 404 before anything asks
 * the API.
 */
export function monthFromParams(year: unknown, month: unknown): CalendarMonth | null {
  if (typeof year !== 'string' || typeof month !== 'string') return null
  if (!/^\d{4}$/.test(year) || !/^(0[1-9]|1[0-2])$/.test(month)) return null
  return { year: Number(year), month: Number(month) }
}

export function dayFromParams(year: unknown, month: unknown, day: unknown): CalendarDay | null {
  const found = monthFromParams(year, month)
  if (!found || typeof day !== 'string' || !/^\d{2}$/.test(day)) return null
  const value = { ...found, day: Number(day) }
  return isRealDay(value) ? value : null
}

/** The archive's addresses, without the locale prefix. */
export const ARCHIVE_PATH = '/archiv'

export function monthPath({ year, month }: CalendarMonth): string {
  return `${ARCHIVE_PATH}/${year}/${pad2(month)}`
}

export function dayPath(day: CalendarDay): string {
  return `${monthPath(day)}/${pad2(day.day)}`
}

/** The archive address of a day the API named, or null for a malformed one. */
export function dayPathOf(value: string): string | null {
  const day = parseIsoDay(value)
  return day ? dayPath(day) : null
}

/**
 * Noon UTC on the day, for handing to a date formatter pinned to Zurich.
 *
 * Noon, because Zurich is one or two hours ahead of UTC: the instant is on the
 * same calendar day in Switzerland in winter and in summer, so the formatter
 * prints the date it was given.
 */
export function dayInstant({ year, month, day }: CalendarDay): Date {
  return new Date(Date.UTC(year, month - 1, day, 12))
}

/** 0 for Monday to 6 for Sunday, the Swiss week. */
export function weekdayOf({ year, month, day }: CalendarDay): number {
  return (new Date(Date.UTC(year, month - 1, day)).getUTCDay() + 6) % 7
}

/** Seven noon instants, Monday first, for printing the weekday names in a locale. */
export function weekInstants(): Date[] {
  // 7 December 2026 is a Monday; any Monday would do.
  return Array.from({ length: 7 }, (_, index) => dayInstant({ year: 2026, month: 12, day: 7 + index }))
}

export interface CalendarCell {
  day: number
  date: string
  /** How many stories began that day; 0 for a day without any. */
  count: number
}

/**
 * One month as weeks of seven cells, Monday first.
 *
 * A cell is null where the week reaches into the month before or after: the
 * grid is always whole weeks, so a month that starts on a Sunday opens with
 * six blanks, and one that ends on a Monday closes with six.
 */
export function monthGrid(
  { year, month }: CalendarMonth,
  counts: ReadonlyMap<string, number> = new Map()
): (CalendarCell | null)[][] {
  const cells: (CalendarCell | null)[] = Array.from(
    { length: weekdayOf({ year, month, day: 1 }) },
    () => null
  )
  for (let day = 1; day <= daysInMonth(year, month); day++) {
    const date = isoDay({ year, month, day })
    cells.push({ day, date, count: counts.get(date) ?? 0 })
  }
  while (cells.length % 7) cells.push(null)
  const weeks: (CalendarCell | null)[][] = []
  for (let start = 0; start < cells.length; start += 7) weeks.push(cells.slice(start, start + 7))
  return weeks
}

export interface ArchiveMonth<D extends DayCount = DayCount> extends CalendarMonth {
  storyCount: number
  /** Newest first, as the API lists them. */
  days: D[]
}

export interface ArchiveYear<D extends DayCount = DayCount> {
  year: number
  storyCount: number
  /** January to December, as a calendar prints them. */
  months: ArchiveMonth<D>[]
}

function monthKey({ year, month }: CalendarMonth): number {
  return year * 12 + (month - 1)
}

/**
 * The days with stories, grouped into months and the months into years,
 * whatever order the days came in.
 *
 * Years run newest first, because the reader arrives for the recent past.
 * Inside a year the months run January to December: a year of month grids is
 * a calendar, and one that opens on December reads as broken (owner,
 * 2026-12-14). The days inside a month stay newest first, which is the order
 * of the month page's list.
 *
 * A day the API should never send (a malformed date) is dropped rather than
 * filed under a guess.
 */
export function archiveYears<D extends DayCount>(days: readonly D[]): ArchiveYear<D>[] {
  const months = new Map<number, ArchiveMonth<D>>()
  const dated = days
    .map(day => ({ day, at: parseIsoDay(day.date) }))
    .filter((entry): entry is { day: D, at: CalendarDay } => entry.at !== null)
    .sort((a, b) => b.day.date.localeCompare(a.day.date))
  for (const { day, at } of dated) {
    const key = monthKey(at)
    let entry = months.get(key)
    if (!entry) {
      entry = { year: at.year, month: at.month, storyCount: 0, days: [] }
      months.set(key, entry)
    }
    entry.days.push(day)
    entry.storyCount += day.story_count
  }
  const years: ArchiveYear<D>[] = []
  for (const month of months.values()) {
    let year = years.at(-1)
    if (year?.year !== month.year) {
      year = { year: month.year, storyCount: 0, months: [] }
      years.push(year)
    }
    year.months.push(month)
    year.storyCount += month.storyCount
  }
  for (const year of years) year.months.sort((x, y) => x.month - y.month)
  return years
}

/** Every month that has stories, in the order `archiveYears` files them. */
export function archiveMonths<D extends DayCount>(days: readonly D[]): ArchiveMonth<D>[] {
  return archiveYears(days).flatMap(year => year.months)
}

/** One month out of the archive, or null when it has no stories. */
export function findMonth<D extends DayCount>(
  months: readonly ArchiveMonth<D>[],
  wanted: CalendarMonth
): ArchiveMonth<D> | null {
  return months.find(month => month.year === wanted.year && month.month === wanted.month) ?? null
}

/**
 * The nearest earlier and later months that have stories.
 *
 * Nearest with stories rather than the neighbouring calendar month, so a
 * month page never links to a month that answers 404 when the archive has a
 * gap. Works for a month that has no stories itself, too.
 */
export function neighbourMonths(
  months: readonly CalendarMonth[],
  around: CalendarMonth
): { previous: CalendarMonth | null, next: CalendarMonth | null } {
  const here = monthKey(around)
  let previous: CalendarMonth | null = null
  let next: CalendarMonth | null = null
  for (const month of months) {
    const key = monthKey(month)
    if (key < here && (!previous || key > monthKey(previous))) previous = month
    if (key > here && (!next || key < monthKey(next))) next = month
  }
  return {
    previous: previous ? { year: previous.year, month: previous.month } : null,
    next: next ? { year: next.year, month: next.month } : null
  }
}

/** The day the archive began: the earliest day with stories. */
export function firstDay(days: readonly DayCount[]): string | null {
  let first: string | null = null
  for (const day of days) {
    if (parseIsoDay(day.date) && (first === null || day.date < first)) first = day.date
  }
  return first
}

/**
 * A bare «08:14» in a column is a number until it is read as a time, and it
 * sits beside counts. Each language marks a time of day its own way.
 */
const CLOCK: Record<string, (hour: string, minute: string) => string> = {
  de: (hour, minute) => `${hour}:${minute} Uhr`,
  fr: (hour, minute) => `${hour} h ${minute}`,
  it: (hour, minute) => `ore ${hour}:${minute}`
}

/**
 * The archive's dates in words, in one of the site's languages, for the pages
 * and their Markdown twins alike so the two cannot name a day differently.
 *
 * Month and weekday names come from `Intl`, pinned to Swiss time by
 * `swissDateFormat`. French and Italian write them in lower case inside a
 * sentence («en décembre 2026»); `standalone` capitalises the first letter
 * for where a name opens a heading or a link, which is how both languages
 * print it there.
 */
export function archiveFormat(locale: string) {
  const monthName = swissDateFormat(locale, { month: 'long' })
  const monthYear = swissDateFormat(locale, { month: 'long', year: 'numeric' })
  const dayMonth = swissDateFormat(locale, { day: 'numeric', month: 'long' })
  const date = swissDateFormat(locale, { day: 'numeric', month: 'long', year: 'numeric' })
  const weekdayDayMonth = swissDateFormat(locale, { weekday: 'long', day: 'numeric', month: 'long' })
  const full = swissDateFormat(locale, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })
  const clock = swissDateFormat(locale, { hour: '2-digit', minute: '2-digit' })
  const asTime = CLOCK[locale] ?? CLOCK.de!
  const narrowWeekday = swissDateFormat(locale, { weekday: 'narrow' })
  const longWeekday = swissDateFormat(locale, { weekday: 'long' })
  const numbers = new Intl.NumberFormat(swissLocale(locale))
  const first = (month: CalendarMonth) => dayInstant({ ...month, day: 1 })
  return {
    /** «Dezember», «décembre». */
    month: (month: CalendarMonth) => monthName.format(first(month)),
    /** «Dezember 2026», «décembre 2026». */
    monthYear: (month: CalendarMonth) => monthYear.format(first(month)),
    /** «10. Dezember», «10 décembre». */
    dayMonth: (day: CalendarDay) => dayMonth.format(dayInstant(day)),
    /** «10. Dezember 2026», «10 décembre 2026». */
    date: (day: CalendarDay) => date.format(dayInstant(day)),
    /**
     * «10.», «10»: the day as it stands in front of its month, punctuation
     * included, which German writes and French and Italian do not.
     */
    dayOfMonth: (day: CalendarDay) => {
      const parts = dayMonth.formatToParts(dayInstant(day))
      const at = parts.findIndex(part => part.type === 'day')
      const after = parts[at + 1]?.type === 'literal' ? parts[at + 1]!.value.trim() : ''
      return `${parts[at]?.value ?? day.day}${after}`
    },
    /** «Mittwoch, 10. Dezember». */
    weekdayDayMonth: (day: CalendarDay) => weekdayDayMonth.format(dayInstant(day)),
    /** «Mittwoch, 10. Dezember 2026», «mercredi 10 décembre 2026». */
    full: (day: CalendarDay) => full.format(dayInstant(day)),
    /** The time of day an instant falls on in Switzerland: «08:14 Uhr». */
    clock: (instant: string) => {
      const parts = clock.formatToParts(new Date(instant))
      const part = (type: string) => parts.find(p => p.type === type)?.value ?? ''
      return asTime(part('hour'), part('minute'))
    },
    /** Monday first: the column heads and their full names. */
    weekdays: weekInstants().map(at => ({ short: narrowWeekday.format(at), long: longWeekday.format(at) })),
    number: (value: number) => numbers.format(value)
  }
}

export type ArchiveFormat = ReturnType<typeof archiveFormat>

/** The first letter in upper case, for a date that opens a heading or a link. */
export function standalone(text: string): string {
  return text.charAt(0).toLocaleUpperCase() + text.slice(1)
}
