<script setup lang="ts">
import { onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import Map from 'ol/Map.js'
import View from 'ol/View.js'
import TileLayer from 'ol/layer/Tile.js'
import VectorLayer from 'ol/layer/Vector.js'
import OSM from 'ol/source/OSM.js'
import VectorSource from 'ol/source/Vector.js'
import GeoJSON from 'ol/format/GeoJSON.js'
import { fromLonLat } from 'ol/proj.js'
import { Circle as CircleStyle, Fill, Stroke, Style, Text } from 'ol/style.js'
import type { DataMode, Facility, ScenarioTime } from '../types/api'
import { api } from '../api/client'

const props = defineProps<{
  mode: DataMode
  dataReady: boolean
  time: ScenarioTime
  threshold: number
  coverageActive: boolean
  selectedFacilityIds: string[]
  focusFacilityId: string | null
}>()
const emit = defineEmits<{ facilitySelected: [facilityId: string] }>()

const target = ref<HTMLDivElement | null>(null)
const mapMessage = ref('')
const baseMapFailed = ref(false)
const layersVisible = reactive({ study_area: true, roads: true, population: true, coverage: true, facilities: true, selected: true })
let map: Map | undefined
let currentLayers: Record<string, VectorLayer<VectorSource>> = {}
let baseLayer: TileLayer<OSM> | undefined

const layerNames: Record<string, string> = {
  study_area: '抽象范围', roads: '测试线要素', population: '儿童人口点', coverage: '覆盖状态', facilities: '医疗机构点', selected: '优化候选',
}

function layerStyle(name: string) {
  return (feature: import('ol/Feature.js').default) => {
    const props = feature.getProperties()
    if (name === 'study_area') return new Style({ fill: new Fill({ color: 'rgba(61, 112, 165, 0.06)' }), stroke: new Stroke({ color: '#89a6c5', width: 1.5, lineDash: [8, 5] }) })
    if (name === 'roads') return new Style({ stroke: new Stroke({ color: '#9aa9ba', width: 2, lineDash: [5, 5] }) })
    if (name === 'population' || name === 'coverage') {
      const color = name === 'population' ? '#7892ac' : props.coverage_status === 'covered' ? '#1b9b84' : props.coverage_status === 'unknown' ? '#d99226' : '#c36c75'
      return new Style({ image: new CircleStyle({ radius: name === 'coverage' ? 7 : 5, fill: new Fill({ color }), stroke: new Stroke({ color: '#fff', width: 1.5 }) }) })
    }
    const selected = name === 'selected' || props.selected === true
    const available = props.out21 === '1' || props.out14 === '1'
    const label = String(props.name || '')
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
  map.addLayer(layer)
}

async function refreshLayers() {
  if (!map) return
  currentLayers = {}
  map.getLayers().clear()
  mapMessage.value = ''
  baseMapFailed.value = false
  if (!props.dataReady) {
    mapMessage.value = props.mode === 'real_validated' ? '真实空间图层待接入' : '合成演示数据不可用'
    return
  }

  if (props.mode === 'real_validated') {
    baseLayer = new TileLayer({ source: new OSM(), opacity: 0.68 })
    baseLayer.getSource()?.on('tileloaderror', () => { baseMapFailed.value = true })
    map.addLayer(baseLayer)
  }

  const query = { mode: props.mode }
  const required = await Promise.allSettled([
    api.getLayer('study_area', query),
    api.getLayer('roads', query),
    api.getLayer('population', query),
    api.getLayer('facilities', query),
  ])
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
  fitToVisibleFeatures()
}

async function refreshAnalysisLayers() {
  if (!map || !props.dataReady) return
  const coverageLayer = currentLayers.coverage
  if (coverageLayer) map.removeLayer(coverageLayer)
  delete currentLayers.coverage
  if (props.coverageActive) {
    try {
      const result = await api.getLayer('coverage', { mode: props.mode, time: props.time, threshold_m: props.threshold })
      addGeoJsonLayer('coverage', result, layersVisible.coverage)
    } catch {
      mapMessage.value = '覆盖图层暂不可用；可重新运行分析。'
    }
  }
  const selectedLayer = currentLayers.selected
  if (selectedLayer) map.removeLayer(selectedLayer)
  delete currentLayers.selected
  if (props.selectedFacilityIds.length) {
    try {
      const result = await api.getLayer('selected', { mode: props.mode, facility_ids: props.selectedFacilityIds.join(',') })
      addGeoJsonLayer('selected', result, layersVisible.selected)
    } catch {
      mapMessage.value = '优化机构位置图层暂不可用。'
    }
  }
}

function fitToVisibleFeatures() {
  if (!map) return
  const sources = Object.values(currentLayers).map((layer) => layer.getSource()).filter((source): source is VectorSource => Boolean(source))
  const extent = sources.reduce((merged, source) => {
    const next = source.getExtent()
    if (!Number.isFinite(next[0])) return merged
    if (!Number.isFinite(merged[0])) return [...next] as typeof merged
    return [Math.min(merged[0], next[0]), Math.min(merged[1], next[1]), Math.max(merged[2], next[2]), Math.max(merged[3], next[3])] as typeof merged
  }, [Infinity, Infinity, -Infinity, -Infinity] as [number, number, number, number])
  if (extent.every(Number.isFinite)) map.getView().fit(extent, { padding: [56, 44, 56, 44], maxZoom: 13, duration: 250 })
}

function toggleLayer(name: keyof typeof layersVisible) {
  layersVisible[name] = !layersVisible[name]
  currentLayers[name]?.setVisible(layersVisible[name])
}

function focusFacility(facilityId: string) {
  const feature = currentLayers.facilities?.getSource()?.getFeatures().find((item) => item.get('facility_id') === facilityId)
  const coordinate = feature?.getGeometry()?.getClosestPoint(map?.getView().getCenter() || [0, 0])
  if (coordinate && map) map.getView().animate({ center: coordinate, zoom: Math.max(map.getView().getZoom() || 8, 11), duration: 350 })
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

watch(() => [props.mode, props.dataReady], () => void refreshLayers())
watch(() => [props.time, props.threshold, props.coverageActive, [...props.selectedFacilityIds].join('|')], () => void refreshAnalysisLayers())
watch(() => props.focusFacilityId, (facilityId) => { if (facilityId) focusFacility(facilityId) })
watch(layersVisible, () => {
  Object.entries(layersVisible).forEach(([name, visible]) => currentLayers[name]?.setVisible(visible))
})

onBeforeUnmount(() => {
  map?.setTarget(undefined)
  map = undefined
})
</script>

<template>
  <div class="map-frame">
    <div ref="target" class="map-viewport" role="application" aria-label="儿科医疗服务空间分析地图"></div>
    <div class="map-layer-switcher" aria-label="地图图层控制">
      <span class="map-tools-title">图层</span>
      <button v-for="(label, name) in layerNames" :key="name" type="button" :class="{ active: layersVisible[name as keyof typeof layersVisible] }" @click="toggleLayer(name as keyof typeof layersVisible)">
        <span class="layer-dot" :class="`layer-dot-${name}`"></span>{{ label }}
      </button>
    </div>
    <div v-if="mode === 'synthetic_demo'" class="map-synthetic-note">抽象合成坐标 · 无真实底图 · 测试几何不参与距离计算</div>
    <div v-if="mapMessage" class="map-message">{{ mapMessage }}</div>
    <div v-if="baseMapFailed" class="basemap-warning">在线底图未加载，保留本地图层。</div>
    <div class="map-scale-note">GeoJSON 按 WGS84 读取并转换为地图显示坐标</div>
  </div>
</template>
