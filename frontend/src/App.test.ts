import { mount, flushPromises } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App.vue'
import { api } from './api/client'
import { referenceApi } from './api/reference'

vi.mock('./api/client', () => ({
  ApiError: class ApiError extends Error {},
  api: {
    getMeta: vi.fn(),
    getDataStatus: vi.fn(),
    getFacilities: vi.fn(),
    getFacility: vi.fn(),
    calculateCoverage: vi.fn(),
    solveOptimization: vi.fn(),
  },
}))
vi.mock('./api/reference', () => ({ referenceApi: { status: vi.fn(), facilities: vi.fn(), facility: vi.fn() } }))
vi.mock('./api/spatialAnalysis', async importOriginal => ({
  ...await importOriginal<typeof import('./api/spatialAnalysis')>(),
  spatialApi: { real: vi.fn().mockRejectedValue(new Error('真实数据情景尚未生成')) },
}))

const pendingStatus = {
  mode: 'real_validated' as const, state: 'pending' as const, data_label: 'UNVERIFIED_DATA', is_synthetic: false,
  message_zh: '真实数据待接入', files: { hospitals: false, population: false, distance_matrix: false }, layer_files: {},
}
const readyStatus = {
  mode: 'synthetic_demo' as const, state: 'ready' as const, data_label: 'SYNTHETIC_TEST_ONLY', is_synthetic: true,
  message_zh: '合成测试数据已校验', files: { hospitals: true, population: true, distance_matrix: true }, layer_files: {},
  validation: { is_complete: true, error_count: 0, warning_count: 0 },
}

beforeEach(() => {
  vi.mocked(referenceApi.status).mockResolvedValue({ state: 'pending', data_label: 'REAL_REFERENCE_ONLY', is_synthetic: false, analysis_ready: false, counts: {}, message_zh: '真实参考图层尚未接入' })
  vi.mocked(api.getMeta).mockResolvedValue({ version: '0.2.0' })
  vi.mocked(api.getDataStatus).mockImplementation(async (mode) => mode === 'synthetic_demo' ? readyStatus : pendingStatus)
  vi.mocked(api.getFacilities).mockResolvedValue({ mode: 'synthetic_demo', data_label: 'SYNTHETIC_TEST_ONLY', is_synthetic: true, count: 0, items: [] })
  vi.mocked(api.calculateCoverage).mockResolvedValue({
    parameters: { mode: 'synthetic_demo', time: '14:00', threshold_m: 3000 }, mode: 'synthetic_demo', dataset_version: null,
    data_source: 'synthetic_test_fixture', data_label: 'SYNTHETIC_TEST_ONLY', is_synthetic: true, status: 'complete',
    summary: { scenario_time: '14:00', threshold_m: 3000, total_population: 300, covered_population: 300, uncovered_population: 0, coverage_rate: 100 },
    by_grid: [], warnings: [],
  })
  vi.mocked(api.solveOptimization).mockResolvedValue({
    mode: 'synthetic_demo', dataset_version: null, data_source: 'synthetic_test_fixture', data_label: 'SYNTHETIC_TEST_ONLY',
    is_synthetic: true, status: 'optimal', summary: { k: 1, candidate_count: 2, selected_facility_ids: ['H002'], baseline_population: 180,
      optimized_population: 280, newly_covered_population: 100, baseline_rate: 60, optimized_rate: 93.3, solver_status: 'Optimal' },
    selected_facilities: [{ facility_id: 'H002', name: 'Synthetic Facility 2', district: 'SYNTHETIC', lon: 1, lat: 1, out14: '1', out21: '0', service_type: 'outpatient_pediatrics', service_time: 'synthetic test', currently_available: null, data_label: 'SYNTHETIC_TEST_ONLY', is_synthetic: true }], by_grid: [], warnings: [],
  })
})

function mountApp() {
  return mount(App, { global: { stubs: { MapCanvas: true } } })
}

async function openSpatial(wrapper: ReturnType<typeof mountApp>) {
  await wrapper.findAll('.sidebar-links button').find(button => button.text() === '空间可达性分析')!.trigger('click')
  await flushPromises()
}

describe('decision workspace data modes', () => {
  it('allows real facility browsing without enabling unvalidated model calculations', async () => {
    vi.mocked(referenceApi.status).mockResolvedValue({ state: 'ready', data_label: 'REAL_REFERENCE_ONLY', is_synthetic: false, analysis_ready: false, counts: { facilities: 147, population: 94, roads: 36362 }, population_total: 112360.1, message_zh: '真实图层已接入' })
    const facility = { facility_id: 'TEST001', name: '测试机构', district: '测试区', lon: 114.3, lat: 30.5, out14: '1', out21: null, service_type: '来源记录', service_time: '', currently_available: true, data_label: 'REAL_REFERENCE_ONLY', is_synthetic: false }
    vi.mocked(referenceApi.facilities).mockResolvedValue({ count: 1, items: [facility] })
    vi.mocked(referenceApi.facility).mockResolvedValue(facility)
    const wrapper = mountApp(); await flushPromises()
    await openSpatial(wrapper)
    expect(wrapper.get('#facility-search').attributes('disabled')).toBeUndefined()
    expect(wrapper.get('[data-testid="run-coverage"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('[data-testid="run-optimization"]').attributes('disabled')).toBeDefined()
    expect(wrapper.text()).toContain('112,360.1')
    expect(wrapper.text()).toContain('36,362')
    await wrapper.get('.facility-row').trigger('click'); await flushPromises()
    expect(referenceApi.facility).toHaveBeenCalledWith('TEST001')
    expect(wrapper.get('.facility-detail').text()).toContain('服务口径待核验')
    wrapper.unmount()
  })
  it('keeps the original analysis actions available alongside the new views', async () => {
    const wrapper = mount(App, { attachTo: document.body, global: { stubs: { MapCanvas: true } } })
    await flushPromises()
    await wrapper.get('#data-mode').setValue('synthetic_demo'); await flushPromises()
    await openSpatial(wrapper)
    await wrapper.findAll('.analysis-nav-grid button').find(b => b.text() === '昼夜对比')!.trigger('click')
    expect(wrapper.get('.integrated-analysis').isVisible()).toBe(true)
    expect(wrapper.get('[aria-label="地图分析区域"]').isVisible()).toBe(false)
    await wrapper.get('[data-testid="run-coverage"]').trigger('click'); await flushPromises()
    expect(wrapper.get('.integrated-analysis').isVisible()).toBe(false)
    expect(wrapper.get('[aria-label="地图分析区域"]').isVisible()).toBe(true)
    expect(wrapper.text()).toContain('100.00%')
    wrapper.unmount()
  })
  it('starts in real mode with pending metrics and no synthetic values', async () => {
    const wrapper = mountApp()
    await flushPromises()
    expect((wrapper.get('#data-mode').element as HTMLSelectElement).value).toBe('real_validated')
    expect(wrapper.get('.overview-metrics').text()).toContain('—')
    await openSpatial(wrapper)
    expect(wrapper.text()).toContain('真实数据待接入')
    expect(wrapper.text()).not.toContain('180')
    expect(api.getDataStatus).toHaveBeenCalledWith('real_validated')
  })

  it('requires explicit synthetic mode selection and labels calculated results', async () => {
    const wrapper = mountApp()
    await flushPromises()
    await wrapper.get('#data-mode').setValue('synthetic_demo')
    await flushPromises()
    expect(wrapper.text()).toContain('SYNTHETIC_TEST_ONLY')
    expect(wrapper.text()).toContain('合成测试数据')
    await openSpatial(wrapper)
    expect(wrapper.text()).toContain('尚未运行分析')
    await wrapper.get('[data-testid="run-coverage"]').trigger('click')
    await flushPromises()
    expect(api.calculateCoverage).toHaveBeenCalledWith({ mode: 'synthetic_demo', time: '14:00', threshold_m: 3000 })
    expect(wrapper.text()).toContain('100.00%')
    expect(wrapper.text()).toContain('SYNTHETIC_TEST_ONLY')
  })

  it('shows optimized facility recommendations from the API', async () => {
    const wrapper = mountApp()
    await flushPromises()
    await wrapper.get('#data-mode').setValue('synthetic_demo')
    await flushPromises()
    await openSpatial(wrapper)
    await wrapper.get('[data-testid="run-optimization"]').trigger('click')
    await flushPromises()
    expect(api.solveOptimization).toHaveBeenCalledWith({ mode: 'synthetic_demo', time: '21:00', threshold_m: 3000, k: 1 })
    expect(wrapper.text()).toContain('280')
    expect(wrapper.text()).toContain('H002')
    expect(wrapper.text()).toContain('SYNTHETIC_TEST_ONLY')
  })
})
