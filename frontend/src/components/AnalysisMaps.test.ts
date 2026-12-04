import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import AnalysisMaps from './AnalysisMaps.vue'
import type { SpatialResult } from '../api/spatialAnalysis'
import { referenceApi, type ReferenceStatus } from '../api/reference'
import fixture from './fixtures/spatial-result.json'

const maps = vi.hoisted(() => [] as any[])
vi.mock('./referenceBasemap', () => ({ createReferenceBasemap: () => ({ setVisible: vi.fn() }) }))
vi.mock('../api/reference', () => ({ referenceApi: { layer: vi.fn() } }))
vi.mock('ol/Map', () => ({ default: class {
  view: any
  layers: any[]
  handlers: Record<string, Function> = {}
  updateSize = vi.fn()
  dispose = vi.fn()
  setTarget = vi.fn()
  constructor(options: any) { this.view = options.view; this.layers = options.layers; vi.spyOn(this.view, 'fit').mockImplementation(() => {}); maps.push(this) }
  getSize() { return [400, 340] }
  addLayer(layer: any) { this.layers.push(layer) }
  on(event: string, handler: Function) { this.handlers[event] = handler }
  forEachFeatureAtPixel(_pixel: any, handler: Function) { return handler(this.layers[1].getSource().getFeatures()[2]) }
} }))
beforeEach(() => {
  maps.length = 0
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
})
const real = () => ({ ...structuredClone(fixture), mode: 'review', label: 'REAL_SOURCE_SCENARIO', map_crs: 'EPSG:3857' }) as unknown as SpatialResult

describe('real analysis maps', () => {
  it('shares one view and the same grid geometries across day and night', async () => {
    const wrapper = mount(AnalysisMaps, { props: { data: real(), view: 'daynight', selectedId: '' } })
    await flushPromises()
    expect(maps).toHaveLength(2)
    expect(maps[0].view).toBe(maps[1].view)
    const geometry = (map: any) => map.layers[1].getSource().getFeatures().map((f: any) => f.getGeometry().getCoordinates())
    expect(geometry(maps[0])).toEqual(geometry(maps[1]))
    maps[0].handlers.singleclick({ pixel: [10, 10] })
    expect(wrapper.emitted('select')?.[0]).toEqual(['G003'])
    wrapper.unmount()
    expect(maps.every(m => m.dispose.mock.calls.length === 1)).toBe(true)
  })
  it('releases old maps when switching to a single gap map', async () => {
    const wrapper = mount(AnalysisMaps, { props: { data: real(), view: 'daynight', selectedId: '' } })
    await flushPromises()
    await wrapper.setProps({ view: 'gaps' }); await flushPromises()
    expect(wrapper.findAll('[role="application"]')).toHaveLength(1)
    expect(maps[0].dispose).toHaveBeenCalledOnce()
    expect(maps[1].dispose).toHaveBeenCalledOnce()
    expect(maps[2].layers).toHaveLength(3)
    wrapper.unmount()
  })
  it('shares visibility and lazily loads same-version context for the comparison maps', async () => {
    const data = real()
    const reference: ReferenceStatus = {
      state: 'ready', data_label: 'REAL_REFERENCE_ONLY', is_synthetic: false, analysis_ready: false,
      dataset_version: data.version, message_zh: '', counts: { roads: 1 },
    }
    const roads = {
      type: 'FeatureCollection' as const, data_label: 'REAL_REFERENCE_ONLY', is_synthetic: false,
      dataset_version: data.version, features: [],
    }
    vi.mocked(referenceApi.layer).mockResolvedValue(roads)
    const wrapper = mount(AnalysisMaps, { props: { data, view: 'daynight', selectedId: '', reference } })
    await flushPromises()
    const options = wrapper.findAll('.analysis-layer-options button')
    const grids = options.find(button => button.text() === '覆盖状态网格')!
    const roadButton = options.find(button => button.text() === '道路网络')!
    expect(referenceApi.layer).not.toHaveBeenCalled()
    await grids.trigger('click')
    expect(maps.every(map => !map.layers[1].getVisible())).toBe(true)
    await roadButton.trigger('click')
    await flushPromises()
    expect(referenceApi.layer).toHaveBeenCalledExactlyOnceWith('roads')
    expect(roadButton.attributes('aria-pressed')).toBe('true')
    expect(maps.every(map => map.layers[2].getVisible())).toBe(true)
    await wrapper.setProps({ view: 'gaps' })
    await flushPromises()
    expect(maps[2].layers[1].getVisible()).toBe(false)
    expect(maps[2].layers[3].getVisible()).toBe(true)
    await roadButton.trigger('click')
    expect(maps[2].layers[3].getVisible()).toBe(false)
    expect(referenceApi.layer).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })
})
