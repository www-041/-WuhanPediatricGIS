<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import Map from 'ol/Map.js'
import View from 'ol/View.js'
import TileLayer from 'ol/layer/Tile.js'
import VectorLayer from 'ol/layer/Vector.js'
import OSM from 'ol/source/OSM.js'
import VectorSource from 'ol/source/Vector.js'
import GeoJSON from 'ol/format/GeoJSON.js'
import { fromLonLat } from 'ol/proj.js'
import { Circle as CircleStyle, Fill, Stroke, Style, Text } from 'ol/style.js'
import type { DataMode, ScenarioTime } from '../types/api'
import { api } from '../api/client'
import { referenceApi } from '../api/reference'

const props = defineProps<{
  mode: DataMode
  dataReady: boolean
  time: ScenarioTime
  threshold: number
  coverageActive: boolean
  selectedFacilityIds: string[]
  focusFacilityId: string | null
  active?: boolean
  referenceReady?: boolean
}>()
const emit = defineEmits<{ facilitySelected: [facilityId: string] }>()

const target = ref<HTMLDivElement | null>(null)
const mapMessage = ref('')
const baseMapFailed = ref(false)
const loadedLayers = ref(new Set<string>())
const layersVisible = reactive({ study_area: true, roads: true, population: true, coverage: true, facilities: true, selected: true })
let map: Map | undefined
let currentLayers: Record<string, VectorLayer<VectorSource>> = {}
let baseLayer: TileLayer<OSM> | undefined
let currentMode: DataMode | undefined
let layerGeneration = 0
let analysisGeneration = 0

const layerNames = computed<Record<string, string>>(() => ({
  study_area: props.mode === 'synthetic_demo' ? '抽象范围' : '研究范围',
  roads: props.mode === 'synthetic_demo' ? '测试线要素' : '道路网络',
  population: props.mode === 'synthetic_demo' ? '儿童人口点' : '儿童人口网格', coverage: '覆盖状态', facilities: '医疗机构点', selected: '优化候选',
}))
const referenceOnly = computed(() => props.mode === 'real_validated' && !props.dataReady && props.referenceReady)
const realRoadStyle = new Style({ stroke: new Stroke({ color: '#8195aa', width: 1 }) })
const demoRoadStyle = new Style({ stroke: new Stroke({ color: '#9aa9ba', width: 2, lineDash: [5, 5] }) })
const populationStyles = ['rgba(174,207,232,.32)','rgba(120,174,215,.42)','rgba(65,128,181,.48)','rgba(28,85,136,.57)'].map(color => new Style({ fill: new Fill({ color }), stroke: new Stroke({ color: 'rgba(66,112,151,.45)', width: .8 }) }))

function layerStyle(name: string) {
  return (feature: import('ol/Feature.js').FeatureLike, resolution: number) => {
    const attributes = feature.getProperties()
    if (name === 'study_area') return new Style({ fill: new Fill({ color: 'rgba(61, 112, 165, 0.06)' }), stroke: new Stroke({ color: '#89a6c5', width: 1.5, lineDash: [8, 5] }) })
    if (name === 'roads') return props.mode === 'synthetic_demo' ? demoRoadStyle : realRoadStyle
    if (name === 'population' || name === 'coverage') {
      if (name === 'population' && feature.getGeometry()?.getType().includes('Polygon')) {
        const population = Number(attributes.pop_0_14)
        return populationStyles[population < 500 ? 0 : population < 1000 ? 1 : population < 2000 ? 2 : 3]
      }
      const color = name === 'population' ? '#7892ac' : attributes.coverage_status === 'covered' ? '#1b9b84' : attributes.coverage_status === 'unknown' ? '#d99226' : '#c36c75'
      return new Style({ image: new CircleStyle({ radius: name === 'coverage' ? 7 : 5, fill: new Fill({ color }), stroke: new Stroke({ color: '#fff', width: 1.5 }) }) })
    }
    const selected = name === 'selected' || attributes.selected === true
    const available = attributes[props.time === '21:00' ? 'out21' : 'out14'] === '1'
    const label = props.mode === 'synthetic_demo' || resolution < 18 || props.focusFacilityId === attributes.facility_id ? String(attributes.name || '') : ''
    return new Style({
      image: new CircleStyle({ radius: selected ? 9 : 7, fill: new Fill({ color: selected ? '#e69a29' : available ? '#1d5f9f' : '#8493a5' }), stroke: new Stroke({ color: '#fff', width: 2 }) }),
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
  baseLayer = undefined
  mapMessage.value = ''
  baseMapFailed.value = false
  if (currentMode !== props.mode) {
    currentMode = props.mode
    map.getView().setCenter(fromLonLat(props.mode === 'real_validated' ? [114.35, 30.55] : [2.5, 2]))
    map.getView().setZoom(props.mode === 'real_validated' ? 11 : 4)
  }
  // A reference basemap does not certify the hospitals, OD matrix or model results.
  if (props.mode === 'real_validated') {
    baseLayer = new TileLayer({ source: new OSM(), opacity: 0.68 })
    baseLayer.getSource()?.on('tileloaderror', () => { if (generation === layerGeneration) baseMapFailed.value = true })
    map.addLayer(baseLayer)
  }
  if (!props.dataReady && !referenceOnly.value) {
    mapMessage.value = props.mode === 'real_validated' ? '武汉参考底图 · 医院、人口及分析图层待接入' : '合成演示数据不可用'
    return
  }

  const query = { mode: props.mode }
  const getLayer = (name: string) => referenceOnly.value ? referenceApi.layer(name) : api.getLayer(name, query)
  const required = await Promise.allSettled([
    getLayer('study_area'),
    getLayer('roads'),
    getLayer('population'),
    getLayer('facilities'),
  ])
  if (!map || generation !== layerGeneration) return
  const names = ['study_area', 'roads', 'population', 'facilities']
  required.forEach((result, index) => {
    if (result.status === 'fulfilled') addGeoJsonLayer(names[index], result.value, layersVisible[names[index] as keyof typeof layersVisible])
  })
  if (required.some((result) => result.status === 'rejected')) {
    mapMessage.value = props.mode === 'synthetic_demo'
      ? '部分抽象测试图层无法读取；现有机构和人口图层仍可使用。'
      : '部分 GIS 图层尚未接入；地图操作仍可使用。'
  }
  await refreshAnalysisLayers()
  if (generation !== layerGeneration) return
  fitToVisibleFeatures()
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
  const size = map.getSize()
  if (!size || size[0] <= 0 || size[1] <= 0) return
  const sources = Object.values(currentLayers).map((layer) => layer.getSource()).filter((source): source is VectorSource => Boolean(source))
  const extent = sources.reduce((merged, source) => {
    const next = source.getExtent()
    if (!next || !Number.isFinite(next[0])) return merged
    if (!Number.isFinite(merged[0])) return [...next] as typeof merged
    return [Math.min(merged[0], next[0]), Math.min(merged[1], next[1]), Math.max(merged[2], next[2]), Math.max(merged[3], next[3])] as typeof merged
  }, [Infinity, Infinity, -Infinity, -Infinity] as [number, number, number, number])
  if (extent.every(Number.isFinite)) map.getView().fit(extent, { size, padding: [56, 44, 56, 44], maxZoom: 13, duration: 250 })
}

function toggleLayer(name: keyof typeof layersVisible) {
  layersVisible[name] = !layersVisible[name]
  currentLayers[name]?.setVisible(layersVisible[name])
}

function focusFacility(facilityId: string) {
  const feature = currentLayers.facilities?.getSource()?.getFeatures().find((item) => item.get('facility_id') === facilityId)
  const coordinate = feature?.getGeometry()?.getClosestPoint(map?.getView().getCenter() || [0, 0])
  if (coordinate && map) map.getView().animate({ center: coordinate, zoom: Math.max(map.getView().getZoom() || 8, props.mode === 'real_validated' ? 14 : 11), duration: 350 })
}

onMounted(() => {
  if (!target.value) return
  map = new Map({
    target: target.value,
    layers: [],
    view: new View({ center: fromLonLat([2.5, 2]), zoom: 4, minZoom: 1, maxZoom: 19 }),
  })
  map.on('singleclick', (event) => {
    const feature = map?.forEachFeatureAtPixel(event.pixel, (candidate) => candidate)
    const facilityId = feature?.get('facility_id')
    if (typeof facilityId === 'string') emit('facilitySelected', facilityId)
  })
  void refreshLayers()
})

watch(() => [props.mode, props.dataReady, props.referenceReady], () => void refreshLayers())
watch(() => props.active, async active => {
  if (active !== false) {
    await nextTick()
    map?.updateSize()
    fitToVisibleFeatures()
  }
})
watch(() => [props.time, props.threshold, props.coverageActive, [...props.selectedFacilityIds].join('|')], () => { currentLayers.facilities?.changed(); void refreshAnalysisLayers() })
watch(() => props.focusFacilityId, (facilityId) => { currentLayers.facilities?.changed(); if (facilityId) focusFacility(facilityId) })
watch(layersVisible, () => {
  Object.entries(layersVisible).forEach(([name, visible]) => currentLayers[name]?.setVisible(visible))
})

onBeforeUnmount(() => {
  ++layerGeneration
  ++analysisGeneration
  map?.setTarget(undefined)
  map = undefined
})
</script>

<template>
  <div class="map-frame">
    <div ref="target" class="map-viewport" role="application" aria-label="儿科医疗服务空间分析地图"></div>
    <div class="map-layer-switcher" aria-label="地图图层控制">
      <span class="map-tools-title">图层</span>
      <button v-for="(label, name) in layerNames" :key="name" type="button" :disabled="!loadedLayers.has(name)" :class="{ active: loadedLayers.has(name) && layersVisible[name as keyof typeof layersVisible] }" @click="toggleLayer(name as keyof typeof layersVisible)">
        <span class="layer-dot" :class="`layer-dot-${name}`"></span>{{ label }}
      </button>
    </div>
    <div v-if="mode === 'synthetic_demo'" class="map-synthetic-note">抽象合成坐标 · 无真实底图 · 测试几何不参与距离计算</div>
    <div v-if="referenceOnly && loadedLayers.has('population')" class="map-synthetic-note">真实来源图层 · 人口网格为栅格像元<br />蓝色由浅至深：&lt;500 / 500–999 / 1000–1999 / ≥2000 人<br />服务口径、研究区界及分析结果待核验</div>
    <div v-if="mapMessage" class="map-message">{{ mapMessage }}</div>
    <div v-if="baseMapFailed" class="basemap-warning">部分在线底图加载失败，请检查网络；已载入的专题图层仍保留。</div>
    <div class="map-scale-note">GeoJSON 按 WGS84 读取并转换为地图显示坐标</div>
  </div>
</template>
