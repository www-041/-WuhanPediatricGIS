import { mount } from '@vue/test-utils'
import { expect, it } from 'vitest'
import TrendChart from './TrendChart.vue'

it('shows population gains relative to K=0 and lets users select a scenario', async () => {
  const wrapper = mount(TrendChart, { props: {
    points: [{ k: 3, population: 160, rate: 80 }, { k: 0, population: 110, rate: 55 }, { k: 1, population: 142, rate: 71 }],
    active: 1, interactive: true,
  } })
  expect(wrapper.findAll('.bar span').map(node => node.text())).toEqual(['0', '32', '50'])
  expect(wrapper.findAll('button').map(node => node.text())).toEqual(['K=0', 'K=1', 'K=3'])
  await wrapper.findAll('button')[2]!.trigger('click')
  expect(wrapper.emitted('select')).toEqual([[3]])
})
