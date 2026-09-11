import { describe, expect, it } from 'vitest'
import { LANGUAGES, isLocale, swissDateFormat, swissLocale } from '../../shared/domain/locales'

describe('LANGUAGES', () => {
  it('is the whole country, in reading order', () => {
    expect([...LANGUAGES]).toEqual(['de', 'fr', 'it'])
  })
})

describe('isLocale', () => {
  it('accepts the three site languages', () => {
    for (const code of LANGUAGES) expect(isLocale(code)).toBe(true)
  })

  it('rejects anything else, English included -- there is no English at launch', () => {
    expect(isLocale('en')).toBe(false)
    expect(isLocale('de-CH')).toBe(false)
    expect(isLocale(undefined)).toBe(false)
  })
})

describe('swissLocale', () => {
  it('asks Intl for the Swiss variant of each language', () => {
    expect(LANGUAGES.map(swissLocale)).toEqual(['de-CH', 'fr-CH', 'it-CH'])
  })
})

describe('swissDateFormat', () => {
  /**
   * The pinned zone is what keeps the server's rendering and the browser's
   * identical. Asserted against a fixed instant in summer, when Zurich is two
   * hours ahead of UTC and a host-zone default would show 09:30.
   */
  it('renders an instant on the newsroom clock, whatever the host zone is', () => {
    const at = new Date('2026-07-01T09:30:00Z')
    const parts = swissDateFormat('de', { hour: '2-digit', minute: '2-digit' }).formatToParts(at)
    expect(parts.find(p => p.type === 'hour')?.value).toBe('11')
    expect(swissDateFormat('de', {}).resolvedOptions().timeZone).toBe('Europe/Zurich')
  })

  it('gives each language its own date order', () => {
    const at = new Date('2026-07-01T09:30:00Z')
    const order = (locale: string) =>
      swissDateFormat(locale, { dateStyle: 'long' }).formatToParts(at).filter(p => p.type !== 'literal').map(p => p.type)
    expect(order('de')).toEqual(['day', 'month', 'year'])
    expect(order('fr')).toEqual(['day', 'month', 'year'])
  })
})
