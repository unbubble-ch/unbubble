// @vitest-environment nuxt
import { describe, expect, it } from 'vitest'
import { mountSuspended } from '@nuxt/test-utils/runtime'
import type { ResolvedCard } from '../../shared/domain/story'
import StoryTrilingualTile from '../../app/components/home/StoryTrilingualTile.vue'
import StoryVoice from '../../app/components/home/StoryVoice.vue'

/**
 * The tiles without a newsroom count still say how many «Einordnungen» the
 * story page lists: the signal is the same on every card, whatever the row.
 */
function card(over: Partial<ResolvedCard> = {}): ResolvedCard {
  const outlet = (id: string) => ({
    id,
    name: id,
    slug: id,
    language: 'de',
    lean_left_max: -15,
    lean_right_min: 15,
    newsroom: { id: `newsroom-${id}` },
    ratings: []
  })
  return {
    id: '00000000-0000-0000-0000-000000000001',
    slug: 'ein-ereignis',
    kind: 'event',
    title: 'Ein Ereignis',
    article_count: 1,
    newsroom_count: 1,
    outlet_slugs: ['nzz'],
    outlets: [outlet('nzz')],
    ...over
  } as unknown as ResolvedCard
}

describe.each([
  ['StoryTrilingualTile', StoryTrilingualTile],
  ['StoryVoice', StoryVoice]
])('%s', (_name, component) => {
  it('names the pieces labelled «Einordnung»', async () => {
    const wrapper = await mountSuspended(component, { props: { story: card({ commentary_count: 2 }) } })
    expect(wrapper.text()).toContain('2 Einordnungen')
  })

  it('says nothing when the story page lists none', async () => {
    const wrapper = await mountSuspended(component, { props: { story: card({ commentary_count: 0 }) } })
    expect(wrapper.text()).not.toContain('Einordnung')
  })
})
