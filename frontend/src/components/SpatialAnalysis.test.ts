import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import SpatialAnalysis from './SpatialAnalysis.vue'
import { spatialApi } from '../api/spatialAnalysis'
import type { SpatialResult } from '../api/spatialAnalysis'
import fixture from './fixtures/spatial-result.json'

vi.mock('../api/spatialAnalysis', async importOriginal => ({
  ...await importOriginal<typeof import('../api/spatialAnalysis')>(),
  spatialApi: { demo: vi.fn(), real: vi.fn(), select: vi.fn(), import: vi.fn(), export: vi.fn() },
}))
vi.mock('./AnalysisMaps.vue', () => ({ default: { props: ['data', 'view', 'selectedId'], template: '<div data-testid="real-maps" />' } }))
const result = () => structuredClone(fixture) as unknown as SpatialResult
beforeEach(() => {
  vi.resetAllMocks()
  vi.mocked(spatialApi.demo).mockResolvedValue(result())
  vi.mocked(spatialApi.real).mockRejectedValue(new Error('真实数据情景尚未生成'))
  vi.mocked(spatialApi.export).mockResolvedValue({ download_url: '/download/0123abcdef' })
})
async function demo(view: 'daynight' | 'gaps' | 'optimization' = 'daynight') {
  const wrapper = mount(SpatialAnalysis, { props: { mode: 'synthetic_demo', view } })
  await wrapper.findAll('button').find(b => b.text() === '载入合成演示')!.trigger('click')
  await flushPromises()
  return wrapper
}
describe('integrated spatial analysis', () => {
  it('requests an explicit mode switch before showing a demo from the formal page', async () => {
    const wrapper = mount(SpatialAnalysis, { props: { mode: 'real_validated', view: 'gaps' } })
    await flushPromises()
    await wrapper.findAll('button').find(b => b.text() === '查看本功能的合成演示')!.trigger('click')
    await flushPromises()
    expect(wrapper.emitted('requestDemo')).toHaveLength(1)
    expect(spatialApi.demo).not.toHaveBeenCalled()
  })
  it('does not load demo automatically or allow it in formal mode', async () => {
    const wrapper = mount(SpatialAnalysis, { props: { mode: 'real_validated', view: 'daynight' } })
    expect(spatialApi.demo).not.toHaveBeenCalled()
    expect(wrapper.text()).not.toContain('载入合成演示')
    expect(wrapper.text()).toContain('正在连接真实分析成果')
    expect(wrapper.findAll('svg')).toHaveLength(0)
  })
  it('uses matching grid paths for both panels and allows grid selection', async () => {
    const wrapper = await demo()
    const maps = wrapper.findAll('svg')
    expect(maps).toHaveLength(2)
    expect(maps[0]!.findAll('.spatial-grid').map(p => p.attributes('d'))).toEqual(maps[1]!.findAll('.spatial-grid').map(p => p.attributes('d')))
    await maps[0]!.findAll('.spatial-grid')[2]!.trigger('click')
    expect(wrapper.get('.spatial-selection').text()).toContain('G003')
    expect(wrapper.get('.spatial-selection').text()).toContain('60')
  })
  it('keeps grid detail folded and filters by grid ID before selection', async () => {
    const wrapper = await demo()
    const disclosure = wrapper.get('.grid-disclosure')
    expect(disclosure.attributes('open')).toBeUndefined()
    expect(disclosure.get('summary').text()).toBe('网格明细（5）')
    await disclosure.get('input').setValue('G003')
    expect(disclosure.findAll('tbody button').map(button => button.text())).toEqual(['G003'])
    await disclosure.get('tbody button').trigger('click')
    expect(wrapper.get('.spatial-selection').text()).toContain('G003')
  })
  it('shows gap ranking, preserves unknown population and filters regions', async () => {
    const data = result(); data.region_summary.unknown_population = 9
    vi.mocked(spatialApi.demo).mockResolvedValue(data)
    const wrapper = await demo('gaps')
    expect(wrapper.get('.spatial-summary').text()).toContain('未知人口9')
    await wrapper.get('input[aria-label="搜索网格或缺口区域"]').setValue('NG002')
    expect(wrapper.findAll('tbody tr')).toHaveLength(1)
    expect(wrapper.get('tbody').text()).toContain('40')
  })
  it('excludes unknown grids from confirmed remaining population', async () => {
    const data = result()
    data.grids.find(g => g.properties.grid_id === 'G005')!.properties.optimization_class = 'unknown'
    vi.mocked(spatialApi.demo).mockResolvedValue(data)
    const wrapper = await demo('optimization')
    expect(wrapper.get('.spatial-summary').text()).toContain('仍未覆盖人口0')
    expect(wrapper.get('tbody').text()).toContain('未知')
  })
  it('preserves valid controls and results when a scenario request fails', async () => {
    const wrapper = await demo('optimization')
    vi.mocked(spatialApi.select).mockRejectedValue(new Error('结果已在另一页面变更'))
    const options = wrapper.get('[aria-label="综合分析K值"]').findAll('button')
    await options.find(button => button.text() === 'K=0')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('另一页面')
    expect(options.find(button => button.text() === 'K=1')!.attributes('aria-pressed')).toBe('true')
    expect(wrapper.get('.spatial-summary').text()).toContain('优化覆盖率93.33%')
    expect(wrapper.get('.interpretation').text()).toContain('较夜间基线累计新增覆盖约 100 人')
  })
  it('updates interpretation and recommendations together when K returns to the baseline', async () => {
    const wrapper = await demo('optimization')
    expect(wrapper.get('.recommendations').text()).toContain('H002')
    vi.mocked(spatialApi.select).mockResolvedValue({
      ...result(), k: 0, selected_facilities: [],
      optimization: { baseline_population: 180, optimized_population: 180, newly_covered_population: 0 },
    })
    await wrapper.get('[aria-label="综合分析K值"]').findAll('button').find(button => button.text() === 'K=0')!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.interpretation').text()).toContain('K=0 夜间现状基线')
    expect(wrapper.get('.recommendations').text()).not.toContain('H002')
    expect(wrapper.get('.spatial-summary').text()).toContain('优化覆盖率60.00%')
  })
  it('does not display a delayed synthetic response after switching to formal mode', async () => {
    let resolve!: (data: SpatialResult) => void
    vi.mocked(spatialApi.demo).mockReturnValue(new Promise(r => { resolve = r }))
    const wrapper = mount(SpatialAnalysis, { props: { mode: 'synthetic_demo', view: 'daynight' } })
    await wrapper.findAll('button').find(b => b.text() === '载入合成演示')!.trigger('click')
    await wrapper.setProps({ mode: 'real_validated' })
    resolve(result()); await flushPromises()
    expect(wrapper.findAll('svg')).toHaveLength(0)
    expect(wrapper.text()).not.toContain('SYNTHETIC_TEST_ONLY')
  })
  it('clears downloads and loaded data on mode switch', async () => {
    const wrapper = await demo()
    await wrapper.get('.export-analysis').trigger('click'); await flushPromises()
    expect(wrapper.get('.download-analysis').attributes('href')).toBe('/spatial-analysis/download/0123abcdef')
    await wrapper.setProps({ mode: 'real_validated' })
    expect(wrapper.find('.download-analysis').exists()).toBe(false)
    expect(wrapper.findAll('svg')).toHaveLength(0)
  })
  it('validates import mode before sending files to the analysis service', async () => {
    const wrapper = mount(SpatialAnalysis, { props: { mode: 'real_validated', view: 'daynight' } })
    await flushPromises()
    await wrapper.findAll('button').find(b => b.text() === '导入成果')!.trigger('click')
    const contents = [{ output_kind: 'synthetic' }, {}, {}, {}]
    for (const [index, content] of contents.entries()) {
      const input = wrapper.findAll('input[type="file"]')[index]!
      Object.defineProperty(input.element, 'files', { configurable: true, value: [{ size: 50, text: async () => JSON.stringify(content) }] })
      await input.trigger('change')
    }
    await wrapper.get('form').trigger('submit'); await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('配置模式不匹配')
    expect(spatialApi.import).not.toHaveBeenCalled()
  })
  it('imports role-based JSON files and renders the validated response', async () => {
    const wrapper = mount(SpatialAnalysis, { props: { mode: 'synthetic_demo', view: 'daynight' } })
    vi.mocked(spatialApi.import).mockResolvedValue(result())
    await wrapper.findAll('button').find(b => b.text() === '导入成果')!.trigger('click')
    const contents = [{ output_kind: 'synthetic' }, { scenarios: [] }, { data_label: 'SYNTHETIC_TEST_ONLY' }, { type: 'FeatureCollection' }]
    for (const [index, content] of contents.entries()) {
      const input = wrapper.findAll('input[type="file"]')[index]!
      Object.defineProperty(input.element, 'files', { configurable: true, value: [{ size: 50, text: async () => JSON.stringify(content) }] })
      await input.trigger('change')
    }
    await wrapper.get('form').trigger('submit'); await flushPromises()
    expect(spatialApi.import).toHaveBeenCalledWith({ config: contents[0], comparison: contents[1], metadata: contents[2], grid: contents[3] })
    expect(wrapper.findAll('svg')).toHaveLength(2)
    expect(wrapper.find('form').exists()).toBe(false)
  })
  it('does not show synthetic results returned to a formal import request', async () => {
    const { matchesMode } = await import('../api/spatialAnalysis')
    expect(matchesMode(result(), 'real_validated')).toBe(false)
    expect(matchesMode({ ...result(), mode: 'review', label: 'REAL_VALIDATED' }, 'real_validated')).toBe(false)
  })
  it('labels real-source results and routes technical scope out of the analysis details', async () => {
    const real = { ...result(), mode: 'review', label: 'REAL_SOURCE_SCENARIO', scenario_scope: { title: '真实数据试算', included_facility_count: 127, excluded_facility_count: 20, method: '最近道路投影', limitations: ['20家时段未知机构未纳入本情景'], large_access_gap_count: 44 } } as SpatialResult
    real.selected_facilities = [{ id: 'WH082', name: '示例源机构', coordinates: [12730000, 3570000] }]
    vi.mocked(spatialApi.real).mockResolvedValue(real)
    const wrapper = mount(SpatialAnalysis, { props: { mode: 'real_validated', view: 'optimization' } })
    await flushPromises()
    expect(spatialApi.real).toHaveBeenCalledOnce()
    expect(spatialApi.demo).not.toHaveBeenCalled()
    expect(wrapper.find('[data-testid="real-maps"]').exists()).toBe(true)
    expect(wrapper.get('.source-scenario-label').text()).toBe('真实数据试算')
    expect(wrapper.get('.analysis-detail-body').text()).not.toContain('最近道路投影')
    expect(wrapper.get('.analysis-detail-body').text()).not.toContain('20家时段未知机构')
    expect(wrapper.emitted('sourceChanged')?.at(-1)?.[0]).toMatchObject({
      version: real.version, label: 'REAL_SOURCE_SCENARIO',
      scenario_scope: { included_facility_count: 127, excluded_facility_count: 20, method: '最近道路投影' },
    })
    expect(wrapper.text()).toContain('示例源机构（WH082）')
    expect(wrapper.text()).not.toContain('使用已验收模型成果')
    expect(wrapper.emitted('realLoaded')).toHaveLength(1)
  })
  it('does not replace synthetic mode with a delayed real-source response', async () => {
    let resolve!: (data: SpatialResult) => void
    vi.mocked(spatialApi.real).mockReturnValue(new Promise(r => { resolve = r }))
    const wrapper = mount(SpatialAnalysis, { props: { mode: 'real_validated', view: 'daynight' } })
    await wrapper.setProps({ mode: 'synthetic_demo' })
    resolve({ ...result(), mode: 'review', label: 'REAL_SOURCE_SCENARIO' }); await flushPromises()
    expect(wrapper.find('[data-testid="real-maps"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('尚未载入合成演示')
  })
})
