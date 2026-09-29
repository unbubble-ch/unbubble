// @vitest-environment nuxt
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mountSuspended } from '@nuxt/test-utils/runtime'
import type { OutletRead } from '../../app/client'
import OutboundLink from '../../app/components/OutboundLink.vue'
import { ageBucket } from '../../app/composables/useAnalytics'

/**
 * The outbound click is the product's one conversion, so what it reports is
 * what every per-newsroom count is built on. These pin the properties that
 * count reads, and the privacy line: no article id leaves the browser.
 */
function outlet(over: Partial<OutletRead> = {}): OutletRead {
  return {
    id: 'le-temps',
    name: 'Le Temps',
    slug: 'le-temps',
    language: 'fr',
    lean_left_max: -15,
    lean_right_min: 15,
    newsroom: { id: 'newsroom-le-temps' },
    ratings: [{ dimension: 'left_right', scale: 'foeg_-100_100', value: 3 }],
    ...over
  } as unknown as OutletRead
}

const tracked = vi.fn()

beforeEach(() => {
  tracked.mockReset()
  window.umami = { track: tracked }
})
afterEach(() => {
  delete window.umami
})

async function mount(props: Record<string, unknown> = {}) {
  return mountSuspended(OutboundLink, {
    props: {
      href: 'https://letemps.example/a',
      outlet: outlet(),
      placement: 'lead',
      article: { id: 'article-1', language: 'fr', paywalled: true, is_opinion: false },
      ...props
    },
    slots: { default: () => 'Titre' }
  })
}

describe('OutboundLink', () => {
  it('opens in a new tab and counts the click against the newsroom', async () => {
    const wrapper = await mount()
    const a = wrapper.find('a')
    expect(a.attributes('target')).toBe('_blank')
    expect(a.attributes('rel')).toContain('noopener')

    await a.trigger('click')

    expect(tracked).toHaveBeenCalledTimes(1)
    const [name, data] = tracked.mock.calls[0]!
    expect(name).toBe('outbound')
    expect(data).toMatchObject({
      outlet: 'le-temps',
      outlet_lang: 'fr',
      article_lang: 'fr',
      site_lang: 'de',
      cross_language: true,
      zone: 'centre',
      placement: 'lead',
      paywalled: true,
      opinion: false
    })
    expect(JSON.stringify(data)).not.toContain('article-1')
  })

  it('counts a middle-click, which opens a tab, but not a right-click, which opens a menu', async () => {
    const wrapper = await mount()
    await wrapper.find('a').trigger('auxclick', { button: 1 })
    await wrapper.find('a').trigger('auxclick', { button: 2 })
    expect(tracked).toHaveBeenCalledTimes(1)
  })

  it('still opens but is not counted when the newsroom is unknown', async () => {
    const wrapper = await mount({ outlet: undefined })
    await wrapper.find('a').trigger('click')
    expect(tracked).not.toHaveBeenCalled()
  })

  it('keeps a caller rel, such as nofollow on a photo credit', async () => {
    const wrapper = await mountSuspended(OutboundLink, {
      props: { href: 'https://x.example', placement: 'photo-credit' },
      attrs: { rel: 'noopener nofollow' }
    })
    expect(wrapper.find('a').attributes('rel')).toBe('noopener nofollow')
  })
})

describe('ageBucket', () => {
  const now = Date.parse('2026-09-29T12:00:00Z')
  it.each([
    ['2026-09-29T07:00:00Z', '<6h'],
    ['2026-09-29T06:00:00Z', '6-24h'],
    ['2026-09-28T12:00:00Z', '1-3d'],
    ['2026-09-26T12:00:00Z', '>3d'],
    [null, 'unknown']
  ])('%s is %s', (iso, bucket) => {
    expect(ageBucket(iso, now)).toBe(bucket)
  })
})
