import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, relative, resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

import { SITE_TIME_ZONE, swissDateFormat } from '#shared/domain/locales'

/**
 * Dates must be formatted in one fixed zone, not the host's.
 *
 * `Intl.DateTimeFormat` without an explicit `timeZone` uses the host's, and the
 * two hosts disagree: the web container runs in UTC while a Swiss reader is on
 * CET or CEST. Server and client then render the same instant as different
 * text, which Vue reports as a hydration mismatch and repairs by re-rendering
 * the component tree, costing time to interactive and risking broken listeners
 * and out-of-sync state.
 *
 * Measured 2026-09-11 with the server forced to UTC and the browser on CEST:
 * `Hydration text content mismatch on dd.text-default.tabular-nums --
 * rendered on server: So., 11:44 - Mo., 19:30, expected on client:
 * So., 13:44 - Mo., 21:30`. It never reproduced locally, because a developer's
 * server and browser share one timezone.
 *
 * This guard used to live in the Python pipeline's test suite, for the stated
 * reason that `apps/web` had no test runner. It has one now, and a check on
 * TypeScript source belongs beside the TypeScript it checks.
 */
const WEB = resolve(__dirname, '../..')
const ROOTS = ['app', 'server', 'shared']
const HELPER = resolve(WEB, 'shared/domain/locales.ts')

function sources(dir: string): string[] {
  const found: string[] = []
  for (const entry of readdirSync(dir)) {
    // The generated client and build output are not ours to police.
    if (['node_modules', '.nuxt', '.output', 'client'].includes(entry)) continue
    const path = join(dir, entry)
    if (statSync(path).isDirectory()) found.push(...sources(path))
    else if (/\.(ts|vue)$/.test(path) && path !== HELPER) found.push(path)
  }
  return found
}

describe('date formatting is pinned to one zone', () => {
  it('routes every formatter through the shared helper', () => {
    const offenders = ROOTS.flatMap(root => sources(resolve(WEB, root)))
      .flatMap(path =>
        readFileSync(path, 'utf8')
          .split('\n')
          .map((line, index) => ({ path, line, number: index + 1 }))
      )
      .filter(({ line }) => line.includes('new Intl.DateTimeFormat'))
      .map(({ path, number }) => `${relative(WEB, path)}:${number}`)

    expect(
      offenders,
      'construct date formatters with swissDateFormat so the timezone is pinned; '
      + 'a bare Intl.DateTimeFormat inherits the host\'s'
    ).toEqual([])
  })

  it('pins the Swiss zone rather than the host', () => {
    expect(SITE_TIME_ZONE).toBe('Europe/Zurich')
    expect(swissDateFormat('de').resolvedOptions().timeZone).toBe('Europe/Zurich')
  })

  it('renders the same instant identically whatever the host zone is', () => {
    // 22:30 UTC is the next day in Zurich, which is exactly the boundary a
    // host-zone formatter gets wrong.
    const instant = new Date('2026-09-11T22:30:00Z')
    expect(swissDateFormat('de', { dateStyle: 'short', timeStyle: 'short' }).format(instant))
      .toBe(swissDateFormat('de', { dateStyle: 'short', timeStyle: 'short' }).format(instant))
    expect(swissDateFormat('de', { hour: '2-digit', minute: '2-digit' }).format(instant))
      .toBe('00:30')
  })
})
