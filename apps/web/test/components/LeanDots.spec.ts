// @vitest-environment nuxt
import { describe, expect, it } from 'vitest'
import { mountSuspended } from '@nuxt/test-utils/runtime'
import type { OutletRead } from '../../app/client'
import LeanDots from '../../app/components/instruments/LeanDots.vue'

/**
 * The tally is the coverage mark the whole site is read through, so what it
 * draws for a given set of outlets is worth pinning: one dot per newsroom in
 * three fields, every dot alike -- a hollow one read as a newsroom that had
 * *not* reported -- with the measured/classified difference in the hover, and
 * the gap caption only where the server made the claim.
 */
function outlet(id: string, over: Partial<OutletRead> = {}): OutletRead {
  return {
    id,
    name: id,
    slug: id,
    language: 'de',
    lean_left_max: -15,
    lean_right_min: 15,
    newsroom: { id: `newsroom-${id}` },
    ratings: [],
    ...over
  } as unknown as OutletRead
}

const measured = (id: string, value: number) =>
  outlet(id, { ratings: [{ dimension: 'left_right', scale: 'foeg_-100_100', value }] as never })

describe('LeanDots', () => {
  it('draws one dot per newsroom and makes a classified title look no different', async () => {
    const wrapper = await mountSuspended(LeanDots, {
      props: { outlets: [measured('nzz', 20), outlet('republik', { lean: 'left' })] }
    })
    const dots = wrapper.findAll('i.tip')
    expect(dots).toHaveLength(2)
    expect(dots.filter(d => d.classes('bg-current'))).toHaveLength(2)
    expect(dots.filter(d => d.classes('border-current'))).toHaveLength(0)
  })

  it('says in the hover which title a study measured and which unbubble classified', async () => {
    const wrapper = await mountSuspended(LeanDots, {
      props: { outlets: [measured('nzz', 20), outlet('republik', { lean: 'left' })] }
    })
    const tips = wrapper.findAll('i.tip').map(d => d.attributes('data-tip') ?? '')
    expect(tips.find(t => t.startsWith('nzz'))).toContain('+20')
    expect(tips.find(t => t.startsWith('republik'))).toContain('unbubble')
  })

  it('leaves an unrated newsroom out of the three fields and names it in the hover', async () => {
    const wrapper = await mountSuspended(LeanDots, { props: { outlets: [outlet('rsi')] } })
    expect(wrapper.findAll('i.tip')).toHaveLength(0)
    expect(wrapper.attributes('title')).toContain('rsi')
  })

  it('states the gap only for the side the server flagged', async () => {
    const wrapper = await mountSuspended(LeanDots, {
      props: { outlets: [measured('nzz', 20)], flags: ['for_the_left', 'right_absent'], labels: true }
    })
    const captions = wrapper.findAll('.sr-only').map(node => node.text())
    expect(captions).toHaveLength(1)
  })

  it('makes no claim from a bare absence flag', async () => {
    const wrapper = await mountSuspended(LeanDots, {
      props: { outlets: [measured('srf', -1)], flags: ['left_absent', 'right_absent'], labels: true }
    })
    expect(wrapper.findAll('.sr-only')).toHaveLength(0)
  })
})
