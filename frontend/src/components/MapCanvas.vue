<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import Map from 'ol/Map.js'
import View from 'ol/View.js'
import MouseWheelZoom from 'ol/interaction/MouseWheelZoom.js'
import { defaults as interactions } from 'ol/interaction/defaults.js'
import { platformModifierKeyOnly } from 'ol/events/condition.js'
import MapLocation from './MapLocation.vue'
import { fitShared, researchExtents, type ResearchExtents, type ResearchLocation } from './researchMap'
import VectorLayer from 'ol/layer/Vector.js'
import VectorSource from 'ol/source/Vector.js'
import GeoJSON from 'ol/format/GeoJSON.js'
import Feature from 'ol/Feature.js'
import Point from 'ol/geom/Point.js'
import { fromLonLat } from 'ol/proj.js'
import { Circle as CircleStyle, Fill, Stroke, Style, Text } from 'ol/style.js'
import type { DataMode, Facility, ScenarioTime } from '../types/api'
import { api } from '../api/client'
import { loadRoads, referenceApi } from '../api/reference'
import { createReferenceBasemap } from './referenceBasemap'
import { statusColors } from '../api/spatialAnalysis'

const props = defineProps<{
  mode: DataMode
  dataReady: boolean
  time: ScenarioTime
  threshold: number
  coverageActive: boolean
  selectedFacilityIds: string[]
  focusedFacility?: Facility | null
  active?: boolean
  scrollZoom?: boolean
  dataVersion?: string | null
  referenceReady?: boolean
  referenceResearchZone?: boolean
  referenceDemandPoints?: boolean
  referenceRoadAccess?: boolean
}>()
const emit = defineEmits<{ facilitySelected: [facilityId: string]; gridSelected: [properties: Record<string, unknown>] }>()

const frame = ref<HTMLDivElement | null>(null)
const target = ref<HTMLDivElement | null>(null)
const layerMenu = ref<HTMLDetailsElement | null>(null)
const mapMessage = ref('')
const layerLoading = ref(false)
const extents = ref<ResearchExtents | null>(null)
const location = ref<ResearchLocation>('main')
const roadsLoading = ref(false)
const baseMapFailed = ref(false)
const loadedLayers = ref(new Set<string>())
const layersVisible = reactive({
  study_area: true, roads: props.mode === 'synthetic_demo', population: true,
  research_zone: false, population_points_layer: false, coverage: true, facilities: true, selected: true,
  access_points: false, access_lines: false,
})
let map: Map | undefined
let currentLayers: Record<string, VectorLayer<VectorSource>> = {}
let focusLayer: VectorLayer<VectorSource> | undefined
let currentMode: DataMode | undefined
let layerGeneration = 0
let analysisGeneration = 0
let resizeObserver: ResizeObserver | undefined

const layerNames = computed<Record<string, string>>(() => ({
  study_area: props.mode === 'synthetic_demo' ? '抽象范围'
    : props.referenceResearchZone ? '武昌区行政边界' : '研究范围',
  ...(props.referenceResearchZone ? { research_zone: '5 km 外扩研究范围' } : {}),
  roads: props.mode === 'synthetic_demo' ? '测试线要素' : '道路网络',
  ...(props.referenceRoadAccess ? { access_points: '路网接入点', access_lines: '路网接入线' } : {}),
  population: props.mode === 'synthetic_demo' ? '儿童人口点' : '儿童人口网格',
  ...(props.referenceDemandPoints ? { population_points_layer: '儿童人口需求点' } : {}),
  coverage: '覆盖状态', facilities: '医疗机构点', selected: '优化候选',
}))
const referenceOnly = computed(() => props.mode === 'real_validated' && !props.dataReady && props.referenceReady)
const realRoadStyle = new Style({ stroke: new Stroke({ color: '#8195aa', width: 1 }) })
const researchZoneStyle = new Style({ stroke: new Stroke({ color: '#53744e', width: 1.5, lineDash: [7, 4] }) })
const demandPointStyle = new Style({ image: new CircleStyle({ radius: 4, fill: new Fill({ color: '#a47826' }),
  stroke: new Stroke({ color: '#fff', width: 1.5 }) }) })
const accessPointStyle = new Style({ image: new CircleStyle({ radius: 4, fill: new Fill({ color: '#237479' }),
  stroke: new Stroke({ color: '#fff', width: 1.5 }) }) })
const accessLineStyle = new Style({ stroke: new Stroke({ color: '#237479', width: 1.8, lineDash: [4, 3] }) })
const demoRoadStyle = new Style({ stroke: new Stroke({ color: '#9aa9ba', width: 2, lineDash: [5, 5] }) })
const populationStops = [
  { label: '少于 500 人', color: 'rgba(174,207,232,.32)' },
  { label: '500–999 人', color: 'rgba(120,174,215,.42)' },
  { label: '1,000–1,999 人', color: 'rgba(65,128,181,.48)' },
  { label: '2,000 人及以上', color: 'rgba(28,85,136,.57)' },
]
const populationStyles = populationStops.map(({ color }) => new Style({ fill: new Fill({ color }), stroke: new Stroke({ color: 'rgba(66,112,151,.45)', width: .8 }) }))
const showPopulationLegend = computed(() => props.mode === 'real_validated' && layersVisible.population && loadedLayers.value.has('population')
  && !(layersVisible.coverage && loadedLayers.value.has('coverage')))

function layerStyle(name: string) {
  return (feature: import('ol/Feature.js').FeatureLike, resolution: number) => {
    const attributes = feature.getProperties()
    if (name === 'study_area') return new Style({ fill: new Fill({ color: 'rgba(61, 112, 165, 0.06)' }), stroke: new Stroke({ color: '#89a6c5', width: 1.5, lineDash: [8, 5] }) })
    if (name === 'roads') return props.mode === 'synthetic_demo' ? demoRoadStyle : realRoadStyle
    if (name === 'research_zone') return researchZoneStyle
    if (name === 'population_points_layer') return demandPointStyle
    if (name === 'access_points') return accessPointStyle
    if (name === 'access_lines') return accessLineStyle
    if (name === 'population' || name === 'coverage') {
      if (name === 'population' && feature.getGeometry()?.getType().includes('Polygon')) {
        const population = Number(attributes.pop_0_14)
        return populationStyles[population < 500 ? 0 : population < 1000 ? 1 : population < 2000 ? 2 : 3]
      }
      const color = name === 'population' ? '#7892ac' : statusColors[String(attributes.coverage_status)] ?? '#adbac8'
      if (feature.getGeometry()?.getType().includes('Polygon')) {
        return new Style({ fill: new Fill({ color: color + 'a6' }), stroke: new Stroke({ color: '#fff', width: 1 }) })
      }
      return new Style({ image: new CircleStyle({ radius: name === 'coverage' ? 7 : 5, fill: new Fill({ color }), stroke: new Stroke({ color: '#fff', width: 1.5 }) }) })
    }
    const selected = name === 'selected' || attributes.selected === true
    const available = attributes[props.time === '21:00' ? 'out21' : 'out14']
    const label = (props.mode === 'synthetic_demo' || resolution < 9) && props.focusedFacility?.facility_id !== attributes.facility_id
      ? String(attributes.name || '') : ''
    return new Style({
      image: new CircleStyle({ radius: selected ? 8 : resolution < 15 ? 5.5 : 4, fill: new Fill({ color: selected ? '#e69a29' : available === '1' ? '#1d5f9f' : available === '0' ? '#8493a5' : '#b98235' }), stroke: new Stroke({ color: '#fff', width: 2 }) }),
      text: new Text({ text: label, font: '600 12px Inter, "Microsoft YaHei", sans-serif', offsetY: -17, fill: new Fill({ color: '#16304f' }), stroke: new Stroke({ color: '#fff', width: 3 }) }),
    })
  }
}

function addGeoJsonLayer(name: string, payload: object, visible = true) {
  if (!map) return
  const source = new VectorSource({
    features: new GeoJSON().readFeatures(payload, { dataProjection: 'EPSG:4326', featureProjection: 'EPSG:3857' }),
  })
  const layer = new VectorLayer({ source, style: layerStyle(name), visible })
  const order: Record<string, number> = {
    roads: 1, study_area: 2, population: 3, research_zone: 4, coverage: 5,
    population_points_layer: 6, access_lines: 7, access_points: 8, facilities: 9, selected: 10,
  }
  layer.setZIndex(order[name] ?? 1)
  layer.set('layerName', name)
  currentLayers[name] = layer
  loadedLayers.value = new Set([...loadedLayers.value, name])
  map.addLayer(layer)
}

async function refreshLayers() {
  if (!map) return
  const generation = ++layerGeneration
  ++analysisGeneration
  currentLayers = {}
  loadedLayers.value = new Set()
  map.getLayers().clear()
  focusLayer = undefined
  mapMessage.value = ''
  layerLoading.value = false
  roadsLoading.value = false
  baseMapFailed.value = false
  if (currentMode !== props.mode) {
    extents.value = null
    location.value = 'main'
    currentMode = props.mode
    layersVisible.roads = props.mode === 'synthetic_demo'
    map.getView().setCenter(fromLonLat(props.mode === 'real_validated' ? [114.35, 30.55] : [2.5, 2]))
    map.getView().setZoom(props.mode === 'real_validated' ? 11 : 4)
  }
  // A reference basemap does not certify the hospitals, OD matrix or model results.
  if (props.mode === 'real_validated') {
    const baseLayer = createReferenceBasemap(() => {
      if (generation === layerGeneration) baseMapFailed.value = true
    })
    map.addLayer(baseLayer)
  }
  if (!props.dataReady && !referenceOnly.value) {
    mapMessage.value = props.mode === 'real_validated' ? '武汉参考底图 · 医院、人口及分析图层待接入' : '合成演示数据不可用'
    if (props.focusedFacility) focusFacility()
    return
  }

  const names: (keyof typeof layersVisible)[] = ['study_area', 'population', 'facilities']
  if (props.mode === 'synthetic_demo' || layersVisible.roads) names.push('roads')
  const extras: (keyof typeof layersVisible)[] = []
  if (props.referenceResearchZone) extras.push('research_zone')
  if (props.referenceDemandPoints) extras.push('population_points_layer')
  if (props.referenceRoadAccess) extras.push('access_lines', 'access_points')
  const requestedLayers = [...names, ...extras]
  layerLoading.value = true
  let fitted = false
  await Promise.all(requestedLayers.map(async name => {
    const fetchLayer = () => getBaseLayer(name, extras.includes(name))
    try {
      const result = await fetchLayer()
      if (!map || generation !== layerGeneration) return
      addGeoJsonLayer(name, result, layersVisible[name])
      if (name === 'study_area') {
        extents.value = props.mode === 'real_validated'
          ? researchExtents(currentLayers.study_area?.getSource()?.getFeatures() ?? []) : null
        if (!props.focusedFacility) {
          fitted = true
          fitToVisibleFeatures()
        }
      }
    } catch {
      if (generation === layerGeneration) mapMessage.value = '部分专题图层加载失败。'
    }
  }))
  if (!map || generation !== layerGeneration) return
  layerLoading.value = false
  await refreshAnalysisLayers()
  if (generation !== layerGeneration) return
  if (props.focusedFacility) focusFacility()
  else if (!fitted) fitToVisibleFeatures()
}

async function refreshAnalysisLayers() {
  if (!map || !props.dataReady) return
  const generation = ++analysisGeneration, parentGeneration = layerGeneration
  const isCurrent = () => Boolean(map) && props.dataReady && generation === analysisGeneration && parentGeneration === layerGeneration
  const coverageLayer = currentLayers.coverage
  if (coverageLayer) map.removeLayer(coverageLayer)
  delete currentLayers.coverage
  loadedLayers.value = new Set([...loadedLayers.value].filter(name => name !== 'coverage'))
  if (props.coverageActive) {
    try {
      const result = await api.getLayer('coverage', { mode: props.mode, time: props.time, threshold_m: props.threshold })
      if (!isCurrent()) return
      addGeoJsonLayer('coverage', result, layersVisible.coverage)
    } catch {
      if (!isCurrent()) return
      mapMessage.value = '覆盖图层暂不可用；可重新运行分析。'
    }
  }
  const selectedLayer = currentLayers.selected
  if (selectedLayer) map.removeLayer(selectedLayer)
  delete currentLayers.selected
  loadedLayers.value = new Set([...loadedLayers.value].filter(name => name !== 'selected'))
  if (props.selectedFacilityIds.length) {
    try {
      const result = await api.getLayer('selected', { mode: props.mode, facility_ids: props.selectedFacilityIds.join(',') })
      if (!isCurrent()) return
      addGeoJsonLayer('selected', result, layersVisible.selected)
    } catch {
      if (!isCurrent()) return
      mapMessage.value = '优化机构位置图层暂不可用。'
    }
  }
}

function fitToVisibleFeatures() {
  if (!map || props.active === false) return
  if (fitShared(map.getView(), [map], extents.value?.[location.value], 250)) return
  const size = map.getSize()
  if (!size || size[0] <= 0 || size[1] <= 0) return
  const layers = currentLayers.study_area ? [currentLayers.study_area] : Object.values(currentLayers).filter(layer => layer.getVisible())
  const sources = layers.map((layer) => layer.getSource()).filter((source): source is VectorSource => Boolean(source))
  const extent = sources.reduce((merged, source) => {
    const next = source.getExtent()
    if (!next || !Number.isFinite(next[0])) return merged
    if (!Number.isFinite(merged[0])) return [...next] as typeof merged
    return [Math.min(merged[0], next[0]), Math.min(merged[1], next[1]), Math.max(merged[2], next[2]), Math.max(merged[3], next[3])] as typeof merged
  }, [Infinity, Infinity, -Infinity, -Infinity] as [number, number, number, number])
  if (extent.every(Number.isFinite)) map.getView().fit(extent, { size, padding: [56, 44, 56, 44], maxZoom: 13, duration: 250 })
}

function locate(scope: ResearchLocation) {
  location.value = scope
  fitToVisibleFeatures()
}

function getBaseLayer(name: string, extra = false) {
  const useReference = referenceOnly.value || extra
  const request = () => useReference ? referenceApi.layer(name) : api.getLayer(name, { mode: props.mode })
  return name === 'roads' && props.dataVersion
    ? loadRoads(`${props.mode}:${useReference}:${props.dataVersion}`, request)
    : request()
}

async function showRoads() {
  const generation = layerGeneration
  roadsLoading.value = true
  try {
    const result = await getBaseLayer('roads')
    if (!map || generation !== layerGeneration) return
    layersVisible.roads = true
    addGeoJsonLayer('roads', result)
  } catch {
    if (generation === layerGeneration) mapMessage.value = '道路图层加载失败。'
  } finally {
    if (generation === layerGeneration) roadsLoading.value = false
  }
}

async function toggleFullscreen() {
  try {
    if (document.fullscreenElement) await document.exitFullscreen()
    else await frame.value?.requestFullscreen?.()
  } catch {
    mapMessage.value = '当前窗口无法进入全屏。'
  }
}

function toggleLayer(name: keyof typeof layersVisible) {
  if (name === 'roads' && !loadedLayers.value.has(name)) { void showRoads(); return }
  layersVisible[name] = !layersVisible[name]
  currentLayers[name]?.setVisible(layersVisible[name])
}

function readCoordinate(value: unknown): number {
  if (typeof value === 'number') return value
  if (typeof value === 'string' && value.trim()) return Number(value)
  return NaN
}

function focusFacility() {
  if (!map) return
  if (focusLayer) map.removeLayer(focusLayer)
  focusLayer = undefined
  const facility = props.focusedFacility
  if (!facility) return
  const lon = readCoordinate(facility.lon)
  const lat = readCoordinate(facility.lat)
  if (!Number.isFinite(lon) || !Number.isFinite(lat) || Math.abs(lon) > 180 || Math.abs(lat) > 85.051129) return
  const coordinate = fromLonLat([lon, lat])
  const feature = new Feature({ geometry: new Point(coordinate), facility_id: facility.facility_id })
  focusLayer = new VectorLayer({
    source: new VectorSource({ features: [feature] }),
    zIndex: 30,
    style: [
      new Style({ image: new CircleStyle({ radius: 19, fill: new Fill({ color: '#d7f66d99' }), stroke: new Stroke({ color: '#4d7247', width: 2 }) }) }),
      new Style({
        image: new CircleStyle({ radius: 9, fill: new Fill({ color: '#223a2d' }), stroke: new Stroke({ color: '#fffefa', width: 3 }) }),
        text: new Text({ text: facility.name, offsetY: -33, font: '700 14px "Microsoft YaHei", sans-serif',
          padding: [5, 8, 5, 8], fill: new Fill({ color: '#223a2d' }), backgroundFill: new Fill({ color: '#fffefa' }),
          backgroundStroke: new Stroke({ color: '#4d7247', width: 1 }) }),
      }),
    ],
  })
  map.addLayer(focusLayer)
  if (props.active === false) return
  const view = map.getView()
  view.cancelAnimations()
  view.animate({ center: coordinate, zoom: Math.max(view.getZoom() ?? 0, facility.is_synthetic ? 11 : 16), duration: 350 })
}

onMounted(() => {
  if (!target.value) return
  map = new Map({
    target: target.value,
    layers: [],
    interactions: props.scrollZoom === false ? interactions({ mouseWheelZoom: false }).extend([new MouseWheelZoom({ condition: platformModifierKeyOnly })]) : undefined,
    view: new View({ center: fromLonLat([2.5, 2]), zoom: 4, minZoom: 1, maxZoom: 19 }),
  })
  if (typeof ResizeObserver !== 'undefined') {
    resizeObserver = new ResizeObserver(() => map?.updateSize())
    resizeObserver.observe(target.value)
  }
  map.on('singleclick', (event) => {
    const feature = map?.forEachFeatureAtPixel(event.pixel, (candidate) => candidate, {
      hitTolerance: 4,
      layerFilter: layer => layer === focusLayer || layer === currentLayers.facilities || layer === currentLayers.selected
        || layer === currentLayers.population_points_layer || layer === currentLayers.population || layer === currentLayers.coverage,
    })
    if (!feature) return
    const facilityId = feature.get('facility_id')
    if (typeof facilityId === 'string') {
      emit('facilitySelected', facilityId)
      return
    }
    const gridId = feature.get('grid_id')
    if (typeof gridId === 'string') emit('gridSelected', feature.getProperties() as Record<string, unknown>)
  })
  void refreshLayers()
})

watch(() => [props.mode, props.dataReady, props.referenceReady, props.referenceResearchZone,
  props.referenceDemandPoints, props.referenceRoadAccess, props.dataVersion], () => void refreshLayers())
watch(() => props.active, async active => {
  if (active !== false) {
    await nextTick()
    map?.updateSize()
    if (props.focusedFacility) focusFacility()
    else fitToVisibleFeatures()
  }
})
watch(() => [props.time, props.threshold, props.coverageActive, [...props.selectedFacilityIds].join('|')], () => { currentLayers.facilities?.changed(); void refreshAnalysisLayers() })
watch(() => props.focusedFacility, () => {
  if (layerMenu.value && props.focusedFacility) layerMenu.value.open = false
  currentLayers.facilities?.changed()
  focusFacility()
})
watch(layersVisible, () => {
  Object.entries(layersVisible).forEach(([name, visible]) => currentLayers[name]?.setVisible(visible))
})

onBeforeUnmount(() => {
  ++layerGeneration
  ++analysisGeneration
  resizeObserver?.disconnect()
  map?.setTarget(undefined)
  map?.dispose?.()
  map = undefined
})
</script>

<template>
  <div ref="frame" class="map-frame" :aria-busy="layerLoading">
    <div ref="target" class="map-viewport" tabindex="0" role="application" aria-label="儿科医疗服务空间分析地图"></div>
    <div class="map-commands" aria-label="地图视图工具">
      <MapLocation :extents="extents" :fallback="loadedLayers.has('study_area')" @locate="locate" />
      <button type="button" @click="toggleFullscreen">全屏</button>
    </div>
    <details v-show="loadedLayers.size" ref="layerMenu" class="map-layer-switcher" aria-label="地图图层控制">
      <summary class="map-tools-title">专题图层</summary>
      <button v-for="(label, name) in layerNames" :key="name" type="button" :disabled="name === 'roads' ? roadsLoading || (!dataReady && !referenceOnly) : !loadedLayers.has(name)" :aria-pressed="loadedLayers.has(name) && layersVisible[name as keyof typeof layersVisible]" :class="{ active: loadedLayers.has(name) && layersVisible[name as keyof typeof layersVisible] }" @click="toggleLayer(name as keyof typeof layersVisible)">
        <span class="layer-dot" :class="`layer-dot-${name}`"></span>{{ name === 'roads' && roadsLoading ? '正在加载道路…' : label }}
      </button>
    </details>
    <div v-if="mode === 'synthetic_demo'" class="map-synthetic-note">抽象合成坐标 · 无真实底图 · 测试几何不参与距离计算</div>
    <div v-if="showPopulationLegend" class="population-legend" aria-label="儿童人口估计值">
      <strong>儿童人口估计值</strong>
      <span v-for="stop in populationStops" :key="stop.label"><i :style="{ background: stop.color }"></i>{{ stop.label }}</span>
      <small v-if="referenceOnly">真实参考图层</small>
    </div>
    <div v-if="loadedLayers.has('coverage') && layersVisible.coverage" class="coverage-legend" aria-label="覆盖图例">
      <span><i style="background:#1b9b84"></i>已覆盖</span>
      <span><i style="background:#c36c75"></i>未覆盖</span>
      <span><i style="background:#adbac8"></i>未知</span>
    </div>
    <div v-else-if="!showPopulationLegend && loadedLayers.has('facilities') && layersVisible.facilities" class="coverage-legend" aria-label="机构状态图例">
      <span><i class="hospital-key" style="background:#1d5f9f"></i>开放</span>
      <span><i class="hospital-key" style="background:#8493a5"></i>未开放</span>
      <span><i class="hospital-key" style="background:#b98235"></i>未知</span>
    </div>
    <div v-if="mapMessage" class="map-message" role="status">{{ mapMessage }} <button type="button" @click="refreshLayers">重试</button></div>
    <div v-if="layerLoading && !loadedLayers.size" class="basemap-warning" role="status">正在加载专题图层…</div>
    <div v-if="baseMapFailed" class="basemap-warning">部分在线底图加载失败，请检查网络；已载入的专题图层仍保留。</div>
  </div>
</template>

<style scoped>
.map-layer-switcher[open] { z-index: 8; max-height: calc(100% - 24px); overflow: auto; }
.layer-dot-research_zone { border-style: dashed; border-color: #53744e; background: transparent; }
.layer-dot-population_points_layer { border-color: #a47826; background: #a47826; }
.layer-dot-access_points { border-color: #237479; background: #237479; }
.layer-dot-access_lines { border: 0; border-top: 2px dashed #237479; border-radius: 0; background: transparent; height: 0; width: 10px; }
.map-commands { position: absolute; top: 8px; left: 46px; z-index: 4; display: flex; gap: 4px; }
.map-commands button { padding: 0 8px; min-height: 30px; color: var(--text); background: var(--card); border: 1px solid var(--divider); border-radius: 6px; font-size: 12px; }
.coverage-legend { position: absolute; bottom: 30px; left: 8px; display: flex; gap: 10px; padding: 6px 8px; border: 1px solid var(--divider); border-radius: 6px; background: var(--card); font-size: 12px; z-index: 4; }
.coverage-legend span { display: inline-flex; gap: 4px; align-items: center; }
.coverage-legend i { width: 9px; height: 9px; border-radius: 2px; }
.coverage-legend .hospital-key { border-radius: 50%; }
.map-synthetic-note + .coverage-legend { bottom: 76px; }
.population-legend { position: absolute; z-index: 5; bottom: 29px; left: 8px; display: grid; grid-template-columns: 1fr 1fr; gap: 4px 8px; padding: 6px 8px; border: 1px solid var(--divider); border-radius: 7px; background: var(--card); color: var(--text); font-size: 12px; }
.population-legend strong, .population-legend small { grid-column: 1 / -1; }
.population-legend span { display: flex; align-items: center; gap: 5px; }
.population-legend i { width: 12px; height: 10px; border: 1px solid #7596b9; }
</style>
