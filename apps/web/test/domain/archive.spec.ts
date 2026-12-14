import { describe, expect, it } from 'vitest'

import {
  archiveMonths, archiveYears, dayFromParams, dayPath, dayPathOf, daysInMonth, findMonth, firstDay,
  monthFromParams, monthGrid, monthPath, neighbourMonths, parseIsoDay, weekdayOf
} from '#shared/domain/archive'

/**
 * The archive's calendar: a Swiss, Monday-first grid, and the months and
 * years the days with stories fall into. Pure date arithmetic, so the
 * boundary cases (leap years, a month that starts on a Sunday, a year
 * boundary, a gap of months without stories) are checked here rather than in
 * a browser.
 */
describe('daysInMonth', () => {
  it.each([
    [2026, 1, 31], [2026, 2, 28], [2028, 2, 29], [2100, 2, 28], [2000, 2, 29],
    [2026, 4, 30], [2026, 12, 31]
  ])('%i-%i has %i days', (year, month, days) => {
    expect(daysInMonth(year, month)).toBe(days)
  })
})

describe('weekdayOf', () => {
  it('counts Monday as 0 and Sunday as 6', () => {
    expect(weekdayOf({ year: 2026, month: 12, day: 7 })).toBe(0)
    expect(weekdayOf({ year: 2026, month: 12, day: 13 })).toBe(6)
  })
})

describe('monthGrid', () => {
  const days = (weeks: ReturnType<typeof monthGrid>) => weeks.map(week => week.map(cell => cell?.day ?? null))

  it('opens a month that starts on a Tuesday with one blank', () => {
    // 1 December 2026 is a Tuesday.
    const weeks = monthGrid({ year: 2026, month: 12 })
    expect(weeks[0]).toHaveLength(7)
    expect(days(weeks)[0]).toEqual([null, 1, 2, 3, 4, 5, 6])
    expect(days(weeks).at(-1)).toEqual([28, 29, 30, 31, null, null, null])
    expect(weeks).toHaveLength(5)
  })

  it('opens a month that starts on a Sunday with six blanks and runs to six weeks', () => {
    // 1 March 2026 is a Sunday; 31 days from Sunday need six rows.
    const weeks = monthGrid({ year: 2026, month: 3 })
    expect(days(weeks)[0]).toEqual([null, null, null, null, null, null, 1])
    expect(weeks).toHaveLength(6)
    expect(days(weeks).at(-1)).toEqual([30, 31, null, null, null, null, null])
  })

  it('fits a 28-day February that starts on a Monday into exactly four weeks', () => {
    // 1 February 2027 is a Monday.
    const weeks = monthGrid({ year: 2027, month: 2 })
    expect(weeks).toHaveLength(4)
    expect(days(weeks)[0]).toEqual([1, 2, 3, 4, 5, 6, 7])
    expect(days(weeks).at(-1)).toEqual([22, 23, 24, 25, 26, 27, 28])
  })

  it('includes 29 February in a leap year', () => {
    const cells = monthGrid({ year: 2028, month: 2 }).flat().filter(Boolean)
    expect(cells).toHaveLength(29)
    expect(cells.at(-1)?.date).toBe('2028-02-29')
  })

  it('has 30 cells for a 30-day month', () => {
    expect(monthGrid({ year: 2026, month: 11 }).flat().filter(Boolean)).toHaveLength(30)
  })

  it('carries each day\'s count, and 0 where nothing began', () => {
    const cells = monthGrid({ year: 2026, month: 12 }, new Map([['2026-12-10', 10]])).flat()
    expect(cells.find(cell => cell?.day === 10)).toEqual({ day: 10, date: '2026-12-10', count: 10 })
    expect(cells.find(cell => cell?.day === 11)?.count).toBe(0)
  })
})

describe('reading an archive address', () => {
  it('accepts exactly the zero-padded form', () => {
    expect(dayFromParams('2026', '12', '09')).toEqual({ year: 2026, month: 12, day: 9 })
    expect(monthFromParams('2026', '01')).toEqual({ year: 2026, month: 1 })
  })

  it.each([
    ['2026', '12', '9'], ['2026', '1', '09'], ['26', '12', '09'], ['2026', '12', '009'],
    ['2026', '13', '01'], ['2026', '00', '01'], ['2026', '02', '30'], ['2026', '04', '31'],
    ['2027', '02', '29'], ['2026', '12', '00'], ['2026', '12', '1a']
  ])('refuses %s/%s/%s', (year, month, day) => {
    expect(dayFromParams(year, month, day)).toBeNull()
  })

  it('refuses a parameter that is not a single string', () => {
    expect(monthFromParams(['2026'], '12')).toBeNull()
    expect(dayFromParams('2026', '12', undefined)).toBeNull()
  })

  it('round-trips through the paths', () => {
    expect(monthPath({ year: 2026, month: 3 })).toBe('/archiv/2026/03')
    expect(dayPath({ year: 2026, month: 3, day: 5 })).toBe('/archiv/2026/03/05')
    expect(dayPathOf('2026-03-05')).toBe('/archiv/2026/03/05')
    expect(dayPathOf('2026-02-30')).toBeNull()
    expect(parseIsoDay('2026-12-10T00:00')).toBeNull()
  })
})

describe('archiveYears', () => {
  const days = [
    { date: '2026-12-02', story_count: 3 },
    { date: '2027-01-01', story_count: 4 },
    { date: '2026-12-31', story_count: 5 },
    { date: '2026-11-30', story_count: 1 },
    { date: '2027-01-15', story_count: 2 },
    { date: 'not-a-date', story_count: 99 }
  ]

  it('groups across a year boundary: years newest first, months January to December', () => {
    const years = archiveYears(days)
    expect(years.map(y => [y.year, y.storyCount])).toEqual([[2027, 6], [2026, 9]])
    expect(years[0]!.months.map(m => [m.month, m.storyCount])).toEqual([[1, 6]])
    expect(years[1]!.months.map(m => [m.month, m.storyCount])).toEqual([[11, 1], [12, 8]])
    expect(years[0]!.months[0]!.days.map(d => d.date)).toEqual(['2027-01-15', '2027-01-01'])
    expect(years[1]!.months[1]!.days.map(d => d.date)).toEqual(['2026-12-31', '2026-12-02'])
  })

  it('drops a date it cannot read rather than filing it under a guess', () => {
    const total = archiveYears(days).reduce((sum, year) => sum + year.storyCount, 0)
    expect(total).toBe(15)
  })

  it('is empty for an empty archive', () => {
    expect(archiveYears([])).toEqual([])
    expect(firstDay([])).toBeNull()
  })

  it('names the first day', () => {
    expect(firstDay(days)).toBe('2026-11-30')
  })
})

describe('neighbourMonths', () => {
  // A gap: nothing in February or March 2027.
  const months = archiveMonths([
    { date: '2027-04-03', story_count: 1 },
    { date: '2027-01-20', story_count: 1 },
    { date: '2026-12-10', story_count: 1 },
    { date: '2026-11-09', story_count: 1 }
  ])

  it('skips months without stories in both directions', () => {
    expect(neighbourMonths(months, { year: 2027, month: 1 })).toEqual({
      previous: { year: 2026, month: 12 },
      next: { year: 2027, month: 4 }
    })
    expect(neighbourMonths(months, { year: 2027, month: 4 }).previous).toEqual({ year: 2027, month: 1 })
  })

  it('has no neighbour past either end', () => {
    expect(neighbourMonths(months, { year: 2026, month: 11 }).previous).toBeNull()
    expect(neighbourMonths(months, { year: 2027, month: 4 }).next).toBeNull()
  })

  it('works around a month that has no stories itself', () => {
    expect(neighbourMonths(months, { year: 2027, month: 2 })).toEqual({
      previous: { year: 2027, month: 1 },
      next: { year: 2027, month: 4 }
    })
  })

  it('finds a month only when it has stories', () => {
    expect(findMonth(months, { year: 2026, month: 12 })?.storyCount).toBe(1)
    expect(findMonth(months, { year: 2027, month: 2 })).toBeNull()
  })
})
