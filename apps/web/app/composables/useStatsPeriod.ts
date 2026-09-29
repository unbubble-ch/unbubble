import { swissDateFormat } from '#shared/domain/locales'
import type { StatsPeriod } from '~/client'

/**
 * The period line under the statistics, the same on /statistik and on the
 * outlet pages.
 *
 * For the first thirty days the window starts on the day the counting began
 * (`COUNTING_SINCE` in unbubble_core.reader_stats), so "the last 30 days"
 * would claim a month the site did not count; it says "since" instead.
 */
export function useStatsPeriod() {
  const { t, locale } = useI18n()
  const format = computed(() => swissDateFormat(locale.value, { day: 'numeric', month: 'long', year: 'numeric' }))
  const day = (iso: string) => format.value.format(new Date(`${iso}T12:00:00`))

  return (period: StatsPeriod) => {
    const days = (Date.parse(period.end) - Date.parse(period.start)) / 86_400_000 + 1
    const key = period.kind === 'rolling_30d' && days < 30 ? 'stats.periodSince' : 'stats.period'
    return t(key, { start: day(period.start), end: day(period.end) })
  }
}
