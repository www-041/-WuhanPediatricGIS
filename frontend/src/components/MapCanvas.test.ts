import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { toLonLat } from 'ol/proj.js'
import VectorTileSource from 'ol/source/VectorTile.js'
import MapCanvas from './MapCanvas.vue'
import { api } from '../api/client'
import { referenceApi } from '../api/reference'
import type { Facility } from '../types/api'

const maps = vi.hoisted(() => [] as any[])
vi.mock('ol/Map.js', () => ({ default: class {
  layers: any[] = []
  view: any
  updateSize = vi.fn()
  constructor(options: any) { this.view = options.view; vi.spyOn(this.view, 'fit').mockImplementation(() => {}); maps.push(this) }
  getView() { return this.view }
  getLayers() { return { clear: () => { this.layers = [] } } }
  addLayer(layer: any) { this.layers.push(layer) }
  removeLayer(layer: any) { this.layers = this.layers.filter(item => item !== layer) }
  getSize() { return [800, 600] }
  on() {}
  setTarget() {}
} }))
vi.mock('../api/client', () => ({ api: { getLayer: vi.fn() } }))
vi.mock('../api/reference', () => ({ referenceApi: { layer: vi.fn() } }))
vi.mock('./referenceBasemap', async () => {
  const { default: VectorTileLayer } = await import('ol/layer/VectorTile.js')
  const { default: Source } = await import('ol/source/VectorTile.js')
  return { createReferenceBasemap: () => new VectorTileLayer({ source: new Source({}) }) }
})
const empty = { type: 'FeatureCollection' as const, data_label: 'SYNTHETIC_TEST_ONLY', is_synthetic: true, features: [] }
const props = { mode: 'real_validated' as const, dataReady: false, time: '14:00' as const, threshold: 3000, coverageActive: false, selectedFacilityIds: [], active: true }
beforeEach(() => { maps.length = 0; vi.clearAllMocks(); vi.mocked(api.getLayer).mockResolvedValue(empty); vi.mocked(referenceApi.layer).mockResolvedValue({ ...empty, data_label: 'REAL_REFERENCE_ONLY', is_synthetic: false }) })

describe('reference map and analysis readiness', () => {
  it('loads real reference layers while analytical requests stay disabled', async () => {
    const wrapper = mount(MapCanvas, { props: { ...props, referenceReady: true, coverageActive: true } })
    await flushPromises()
    expect(referenceApi.layer).toHaveBeenCalledTimes(3)
    expect(api.getLayer).not.toHaveBeenCalled()
    expect(maps[0].layers).toHaveLength(4)
    expect(wrapper.findAll('.map-layer-switcher button').filter(b => b.attributes('disabled') === undefined)).toHaveLength(4)
    expect(wrapper.text()).toContain('人口网格为栅格像元')
    const roads = wrapper.findAll('.map-layer-switcher button').find(button => button.text() === '道路网络')!
    await roads.trigger('click'); await flushPromises()
    expect(referenceApi.layer).toHaveBeenCalledWith('roads')
    expect(maps[0].layers).toHaveLength(5)
    expect(roads.attributes('aria-pressed')).toBe('true')
    wrapper.unmount()
  })
  it('shows Wuhan reference tiles without requesting unaccepted analytical layers', async () => {
    const wrapper = mount(MapCanvas, { props: { ...props, coverageActive: true } })
    await flushPromises()
    expect(maps[0].layers).toHaveLength(1)
    expect(maps[0].layers[0].getSource()).toBeInstanceOf(VectorTileSource)
    const [lon, lat] = toLonLat(maps[0].view.getCenter())
    expect(lon).toBeCloseTo(114.35); expect(lat).toBeCloseTo(30.55)
    expect(api.getLayer).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('医院、人口及分析图层待接入')
    expect(wrapper.findAll('.map-layer-switcher button').every(b => b.attributes('disabled') !== undefined)).toBe(true)
    wrapper.unmount()
  })
  it('keeps synthetic coordinates off the real basemap', async () => {
    const wrapper = mount(MapCanvas, { props: { ...props, mode: 'synthetic_demo', dataReady: true } })
    await flushPromises()
    expect(maps[0].layers.every((layer: any) => !(layer.getSource() instanceof VectorTileSource))).toBe(true)
    expect(wrapper.text()).toContain('抽象合成坐标')
    wrapper.unmount()
  })
  it('discards late synthetic layers after returning to formal mode', async () => {
    const pending: Array<(value: typeof empty) => void> = []
    vi.mocked(api.getLayer).mockImplementation(() => new Promise(resolve => { pending.push(resolve) }))
    const wrapper = mount(MapCanvas, { props: { ...props, mode: 'synthetic_demo', dataReady: true } })
    await wrapper.setProps({ mode: 'real_validated', dataReady: false })
    pending.forEach(resolve => resolve(empty)); await flushPromises()
    expect(maps[0].layers).toHaveLength(1)
    expect(maps[0].layers[0].getSource()).toBeInstanceOf(VectorTileSource)
    expect(wrapper.text()).not.toContain('抽象合成坐标')
    wrapper.unmount()
  })
  it('fits loaded layers after the hidden map becomes visible', async () => {
    vi.mocked(api.getLayer).mockResolvedValue({ ...empty, features: [{ type: 'Feature', geometry: { type: 'Point', coordinates: [2.5, 2] }, properties: {} }] })
    const wrapper = mount(MapCanvas, { props: { ...props, mode: 'synthetic_demo', dataReady: true, active: false } })
    await flushPromises()
    expect(maps[0].view.fit).not.toHaveBeenCalled()
    await wrapper.setProps({ active: true }); await flushPromises()
    expect(maps[0].updateSize).toHaveBeenCalledOnce()
    expect(maps[0].view.fit).toHaveBeenCalledOnce()
    wrapper.unmount()
  })
  it('centers and highlights the selected facility when an older API sends coordinate strings', async () => {
    const wrapper = mount(MapCanvas, { props: { ...props, dataReady: true } })
    await flushPromises()
    const map = maps[0]
    const animate = vi.spyOn(map.view, 'animate').mockImplementation(() => {})
    const facility = {
      facility_id: 'WH001', name: '武汉儿童医院', lon: '114.282639', lat: '30.606028', is_synthetic: false,
    } as unknown as Facility

    await wrapper.setProps({ focusedFacility: facility })
    const animation = animate.mock.calls[0]?.[0] as { center: number[]; zoom: number }
    const [lon, lat] = toLonLat(animation.center)
    expect(lon).toBeCloseTo(114.282639, 6)
    expect(lat).toBeCloseTo(30.606028, 6)
    expect(animation.zoom).toBe(16)
    const highlight = map.layers.at(-1).getSource().getFeatures()[0]
    expect(highlight.get('facility_id')).toBe('WH001')
    expect(highlight.getGeometry().getCoordinates()).toEqual(animation.center)

    await wrapper.setProps({ focusedFacility: { ...facility, lon: '' } as unknown as Facility })
    expect(animate).toHaveBeenCalledTimes(1)
    expect(map.layers.some((layer: any) => layer.getZIndex() === 30)).toBe(false)
    wrapper.unmount()
  })
})
