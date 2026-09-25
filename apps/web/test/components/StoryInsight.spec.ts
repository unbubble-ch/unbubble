// @vitest-environment nuxt
import { describe, expect, it } from 'vitest'
import { mountSuspended } from '@nuxt/test-utils/runtime'
import type { OutletRead } from '../../app/client'
import StoryInsight from '../../app/components/story/StoryInsight.vue'

/**
 * «Was auffällt» names newsrooms so a reader can check each claim against the
 * article, and groups them by measured side. So every mention links to the
 * article, and every rated name carries its side -- attributed in the hover,
 * never asserted without a source.
 */
function outlet(slug: string, name: string, over: Partial<OutletRead> = {}): OutletRead {
  return {
    id: slug,
    name,
    slug,
    language: 'de',
    lean_left_max: -15,
    lean_right_min: 15,
    newsroom: { id: `newsroom-${slug}` },
    ratings: [],
    ...over
  } as unknown as OutletRead
}

const nzz = outlet('nzz', 'NZZ', {
  ratings: [{ dimension: 'left_right', scale: 'foeg_-100_100', value: 20 }] as never
})
const courrier = outlet('le-courrier', 'Le Courrier', { lean: 'left' })
const unrated = outlet('zueritoday', 'ZüriToday')

const INSIGHT
  = 'Die NZZ betont die Kosten, Le Courrier nennt den Entscheid «belle» (schön). '
    + 'ZüriToday bleibt beim Ablauf, während die NZZ die Gegner zuletzt zitiert.'

async function mount() {
  return mountSuspended(StoryInsight, {
    props: {
      insight: INSIGHT,
      outlets: [nzz, courrier, unrated],
      articleUrls: { 'nzz': 'https://nzz.example/a', 'le-courrier': 'https://courrier.example/b' }
    },
    // The AI mark is a Nuxt UI tooltip, which needs the app's provider; it is
    // not what this test is about.
    global: { stubs: { AiMark: true } }
  })
}

describe('StoryInsight', () => {
  it('links every mention of a newsroom, not only the first', async () => {
    const wrapper = await mount()
    const nzzLinks = wrapper.findAll('a[href="https://nzz.example/a"]')
    expect(nzzLinks).toHaveLength(2)
    expect(wrapper.text()).toContain('«belle» (schön)')
  })

  it('rings each rated name with its side and says where the side comes from', async () => {
    const wrapper = await mount()
    const rings = wrapper.findAll('[data-testid="lean-ring"]')
    // Two NZZ mentions and Le Courrier; the unrated title gets none.
    expect(rings).toHaveLength(3)
    expect(rings.map(r => r.find('[aria-hidden="true"]').text())).toEqual(['R', 'L', 'R'])
    expect(rings[0]!.attributes('data-tip')).toContain('fög +20')
    expect(rings[1]!.attributes('data-tip')).toContain('Einstufung unbubble')
  })
})
