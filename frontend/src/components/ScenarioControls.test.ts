import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import ScenarioControls from './ScenarioControls.vue'

describe('scenario controls', () => {
  it('offers the two supported weekday times and emits selection changes', async () => {
    const wrapper = mount(ScenarioControls, { props: { time: '14:00', threshold: 3000, k: 1 } })
    const options = wrapper.findAll('[aria-label="服务时段"] button')
    expect(options.map(option => option.text())).toEqual(['14:00', '21:00'])
    expect(options[0]!.attributes('aria-pressed')).toBe('true')
    await options[1]!.trigger('click')
    expect(wrapper.emitted('update:time')?.[0]).toEqual(['21:00'])
  })

  it('synchronizes numeric parameters and accepts K=0', async () => {
    const wrapper = mount(ScenarioControls, { props: { time: '21:00', threshold: 3000, k: 1 } })
    await wrapper.find('[aria-label="路网距离阈值"] [aria-expanded]').trigger('click')
    await wrapper.find('[data-testid="threshold-input"]').setValue('5000')
    await wrapper.find('[data-testid="k-input"]').setValue('0')
    expect(wrapper.emitted('update:threshold')?.[0]).toEqual([5000])
    expect(wrapper.emitted('update:k')?.[0]).toEqual([0])
  })

  it('disables analysis when distance threshold is invalid', async () => {
    const wrapper = mount(ScenarioControls, { props: { time: '21:00', threshold: 3000, k: 1 } })
    await wrapper.find('[aria-label="路网距离阈值"] [aria-expanded]').trigger('click')
    await wrapper.find('[data-testid="threshold-input"]').setValue('0')
    await wrapper.setProps({ threshold: 0 })
    expect(wrapper.find('[data-testid="run-coverage"]').attributes('disabled')).toBeDefined()
    expect(wrapper.text()).toContain('阈值需在 1–50,000 米之间')
  })

  it('disables optimization when K is fractional or negative', async () => {
    const wrapper = mount(ScenarioControls, { props: { time: '21:00', threshold: 3000, k: 1 } })
    await wrapper.find('[data-testid="k-input"]').setValue('1.5')
    await wrapper.setProps({ k: 1.5 })
    expect(wrapper.find('[data-testid="run-optimization"]').attributes('disabled')).toBeDefined()
    expect(wrapper.text()).toContain('K 需为 0–1,000 之间的整数')
  })

  it('disables both actions while a request is running or data is unavailable', () => {
    const wrapper = mount(ScenarioControls, { props: { time: '21:00', threshold: 3000, k: 1, disabled: true, busy: true } })
    expect(wrapper.find('[data-testid="run-coverage"]').attributes('disabled')).toBeDefined()
    expect(wrapper.find('[data-testid="run-optimization"]').attributes('disabled')).toBeDefined()
  })
})
