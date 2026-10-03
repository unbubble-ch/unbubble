// @vitest-environment nuxt
import { describe, expect, it } from 'vitest'
import { mountSuspended } from '@nuxt/test-utils/runtime'
import type { ResolvedCard } from '../../shared/domain/story'
import StoryTile from '../../app/components/home/StoryTile.vue'

/**
 * The «Einordnung» count in a card's meta row: a plain count beside the
 * newsroom count when the story page lists any, and nothing when it lists
 * none, because «0 Einordnungen» on most cards would be noise.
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
    article_count: 4,
    newsroom_count: 3,
    outlet_slugs: ['nzz', 'srf', 'blick'],
    outlets: [outlet('nzz'), outlet('srf'), outlet('blick')],
    ...over
  } as unknown as ResolvedCard
}

describe('StoryTile', () => {
  it('names the pieces labelled «Einordnung» beside the newsroom count', async () => {
    const wrapper = await mountSuspended(StoryTile, { props: { story: card({ commentary_count: 3 }) } })
    expect(wrapper.text()).toContain('3 Redaktionen · 3 Einordnungen')
  })

  it('uses the singular for one piece', async () => {
    const wrapper = await mountSuspended(StoryTile, { props: { story: card({ commentary_count: 1 }) } })
    expect(wrapper.text()).toContain('1 Einordnung')
    expect(wrapper.text()).not.toContain('1 Einordnungen')
  })

  it('says nothing when the story page lists none', async () => {
    const wrapper = await mountSuspended(StoryTile, { props: { story: card({ commentary_count: 0 }), variant: 'row' } })
    expect(wrapper.text()).toContain('3 Redaktionen')
    expect(wrapper.text()).not.toContain('Einordnung')
  })
})
