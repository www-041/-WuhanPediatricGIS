<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import OlMap from 'ol/Map'
import View from 'ol/View'
import Feature from 'ol/Feature'
import Point from 'ol/geom/Point'
import GeoJSON from 'ol/format/GeoJSON'
import VectorLayer from 'ol/layer/Vector'
import type BaseLayer from 'ol/layer/Base'
import { createReferenceBasemap } from './referenceBasemap'
import VectorSource from 'ol/source/Vector'
import { Fill, Stroke, Style, Circle as CircleStyle, Text } from 'ol/style'
import { boundingExtent } from 'ol/extent'
import { points, statusColors } from '../api/spatialAnalysis'
import type { AnalysisView, SpatialResult } from '../api/spatialAnalysis'
import { referenceApi, type ReferenceStatus } from '../api/reference'

const props = defineProps<{ data: SpatialResult; view: AnalysisView; selectedId: string; reference?: ReferenceStatus | null }>()
const emit = defineEmits<{ select: [id: string] }>()
const targets = ref<Record<string, HTMLDivElement | null>>({})
const panels = computed(() => props.view === 'daynight'
  ? [{ title: '14:00 日间', column: 'day_status' }, { title: '21:00 夜间', column: 'night_status' }]
  : props.view === 'gaps' ? [{ title: '21:00 夜间缺口', column: 'night_status' }]
    : [{ title: 'K = 0 夜间基线', column: 'night_status' }, { title: `K = ${props.data.k ?? '—'} 优化后`, column: 'optimization_class' }])
let maps: OlMap[] = []
let gridLayers: VectorLayer<VectorSource>[] = []
let observer: ResizeObserver | undefined
let buildGeneration = 0
let mounted = false
let fitted = false
let sharedView: View | undefined
const format = new GeoJSON()

const contextLayerNames = ['study_area', 'roads', 'facilities'] as const
type ContextLayer = typeof contextLayerNames[number]
type LayerName = ContextLayer | 'basemap' | 'grid' | 'regions' | 'recommended'
const visible = reactive<Record<LayerName, boolean>>({
  basemap: true, grid: true, regions: true, recommended: true,
  study_area: false, roads: false, facilities: false,
})
const contextState = reactive<Partial<Record<ContextLayer, 'loading' | 'failed'>>>({})
let contextSources: Partial<Record<ContextLayer, VectorSource>> = {}
const layerGroups = new Map<LayerName, BaseLayer[]>()
const contextStyles = {
  study_area: new Style({ stroke: new Stroke({ color: '#456e58', width: 1.5, lineDash: [6, 4] }) }),
  roads: new Style({ stroke: new Stroke({ color: '#63798d', width: 1 }) }),
  facilities: new Style({ image: new CircleStyle({ radius: 4, fill: new Fill({ color: '#1d5f9f' }),
    stroke: new Stroke({ color: '#fff', width: 1.5 }) }) }),
}
const referenceVersion = computed(() => props.reference?.state === 'ready'
  && props.reference.dataset_version === props.data.version ? props.data.version : undefined)
const layerOptions = computed(() => {
  const options: Array<{ name: LayerName; label: string }> = [
    { name: 'basemap', label: '街道底图' }, { name: 'grid', label: '覆盖状态网格' },
  ]
  if (props.view === 'gaps') options.push({ name: 'regions', label: '缺口区域边界' })
  if (props.view === 'optimization') options.push({ name: 'recommended', label: '推荐机构点' })
  if (referenceVersion.value && props.reference?.counts.study_area) options.push({ name: 'study_area', label: '武昌区行政边界' })
  if (referenceVersion.value && props.reference?.counts.roads) options.push({ name: 'roads', label: '道路网络' })
  if (referenceVersion.value && props.reference?.counts.facilities) options.push({ name: 'facilities', label: '医疗机构点' })
  return options
})

function registerLayer<T extends BaseLayer>(name: LayerName, layer: T): T {
  const group = layerGroups.get(name) ?? []
  group.push(layer)
  layerGroups.set(name, group)
  if (!visible[name]) layer.setVisible(false)
  return layer
}

function addContextLayer(map: OlMap, name: ContextLayer, source: VectorSource) {
  const layer = new VectorLayer({ source, style: contextStyles[name], zIndex: name === 'facilities' ? 4 : 1 })
  map.addLayer(registerLayer(name, layer))
}

function isContextLayer(name: LayerName): name is ContextLayer {
  return name === 'study_area' || name === 'roads' || name === 'facilities'
}

async function toggleLayer(name: LayerName) {
  if (!isContextLayer(name) || contextSources[name]) {
    visible[name] = !visible[name]
    layerGroups.get(name)?.forEach(layer => layer.setVisible(visible[name]))
    return
  }
  const version = referenceVersion.value
  if (!version || contextState[name] === 'loading') return
  contextState[name] = 'loading'
  try {
    const data = await referenceApi.layer(name)
    if (!mounted || referenceVersion.value !== version) return
    if (!('dataset_version' in data) || data.dataset_version !== version) {
      throw new Error('参考图层与分析结果的版本不一致。')
    }
    const source = new VectorSource({
      features: format.readFeatures(data, { dataProjection: 'EPSG:4326', featureProjection: 'EPSG:3857' }),
    })
    contextSources[name] = source
    visible[name] = true
    for (const map of maps) addContextLayer(map, name, source)
    delete contextState[name]
  } catch {
    if (mounted && referenceVersion.value === version) contextState[name] = 'failed'
  }
}

function dispose() {
  observer?.disconnect()
  observer = undefined
  for (const map of maps) { map.setTarget(undefined); map.dispose() }
  layerGroups.clear()
  maps = []; gridLayers = []; sharedView = undefined; fitted = false
}
function resizeAndFit() {
  for (const map of maps) map.updateSize()
  if (fitted || !maps.length || !sharedView) return
  const sizes = maps.map(map => map.getSize())
  if (sizes.some(size => !size || !size[0] || !size[1])) return
  const coordinates = props.data.grids.flatMap(g => points(g.geometry)).concat(props.data.selected_facilities.map(f => f.coordinates))
  sharedView.fit(boundingExtent(coordinates), { size: [Math.min(...sizes.map(s => s![0]!)), Math.min(...sizes.map(s => s![1]!))], padding: [25, 25, 25, 25], maxZoom: 14 })
  fitted = true
}
async function rebuild() {
  const generation = ++buildGeneration
  dispose()
  await nextTick()
  if (!mounted || generation !== buildGeneration) return
  sharedView = new View({ projection: 'EPSG:3857', center: [12730000, 3570000], zoom: 11 })
  for (const panel of panels.value) {
    const target = targets.value[panel.column]
    if (!target) continue
    const features = format.readFeatures({ type: 'FeatureCollection', features: props.data.grids.map(g => ({ type: 'Feature', ...g })) }, { dataProjection: props.data.map_crs || 'EPSG:3857', featureProjection: 'EPSG:3857' })
    const gridLayer = new VectorLayer({ source: new VectorSource({ features }), zIndex: 2, style: feature => {
      const state = String(feature.get(panel.column))
      const selected = feature.get('grid_id') === props.selectedId
      return new Style({ fill: new Fill({ color: (statusColors[state] || statusColors.unknown) + 'b8' }), stroke: new Stroke({ color: selected ? '#102c4c' : '#ffffffcc', width: selected ? 3 : 1 }) })
    } })
    const overlays = [registerLayer('basemap', createReferenceBasemap(() => {})), registerLayer('grid', gridLayer)]
    if (props.view === 'gaps') {
      const regions = format.readFeatures({ type: 'FeatureCollection', features: Object.entries(props.data.region_geometries).map(([id, geometry]) => ({ type: 'Feature', geometry, properties: { region_id: id } })) }, { dataProjection: props.data.map_crs || 'EPSG:3857', featureProjection: 'EPSG:3857' })
      overlays.push(registerLayer('regions', new VectorLayer({ source: new VectorSource({ features: regions }), zIndex: 3, style: new Style({ stroke: new Stroke({ color: '#843e52', width: 2, lineDash: [6, 4] }) }) })))
    }
    if (panel.column === 'optimization_class') {
      const facilities = props.data.selected_facilities.map(f => new Feature({ geometry: new Point(f.coordinates), facility_id: f.id }))
      overlays.push(registerLayer('recommended', new VectorLayer({ source: new VectorSource({ features: facilities }), zIndex: 5, style: feature => new Style({ image: new CircleStyle({ radius: 6, fill: new Fill({ color: '#173d66' }), stroke: new Stroke({ color: '#fff', width: 2 }) }), text: new Text({ text: String(feature.get('facility_id')), offsetY: -15, font: '600 11px sans-serif', fill: new Fill({ color: '#153552' }), stroke: new Stroke({ color: '#fff', width: 3 }) }) }) })))
    }
    const map = new OlMap({ target, view: sharedView, layers: overlays })
    for (const name of contextLayerNames) {
      const source = contextSources[name]
      if (source) addContextLayer(map, name, source)
    }
    map.on('singleclick', event => {
      map.forEachFeatureAtPixel(event.pixel, feature => { const id = feature.get('grid_id'); if (id) { emit('select', String(id)); return true } return undefined }, { layerFilter: layer => layer === gridLayer })
    })
    maps.push(map); gridLayers.push(gridLayer)
  }
  observer = new ResizeObserver(resizeAndFit)
  for (const target of Object.values(targets.value)) if (target) observer.observe(target)
  resizeAndFit()
}
onMounted(() => { mounted = true; void rebuild() })
watch(() => [props.data.revision, props.view], () => { if (mounted) void rebuild() })
watch(referenceVersion, () => {
  contextSources = {}
  for (const name of contextLayerNames) {
    visible[name] = false
    delete contextState[name]
    layerGroups.get(name)?.forEach(layer => layer.setVisible(false))
  }
})
watch(() => props.selectedId, () => { for (const layer of gridLayers) layer.changed() })
onBeforeUnmount(() => { mounted = false; ++buildGeneration; dispose() })
</script>

<template>
  <details class="analysis-layer-menu">
    <summary>专题图层</summary>
    <div class="analysis-layer-options" role="group" aria-label="结果地图图层">
      <button v-for="option in layerOptions" :key="option.name" type="button"
        :aria-pressed="visible[option.name]" :disabled="isContextLayer(option.name) && contextState[option.name] === 'loading'"
        @click="toggleLayer(option.name)">
        {{ option.label }}<template v-if="isContextLayer(option.name) && contextState[option.name]"> · {{ contextState[option.name] === 'loading' ? '加载中' : '重试' }}</template>
      </button>
    </div>
  </details>
  <div class="real-analysis-maps" :class="{ single: view === 'gaps' }">
    <figure v-for="panel in panels" :key="panel.column">
      <figcaption>{{ panel.title }}</figcaption>
      <div :ref="element => { targets[panel.column] = element as HTMLDivElement | null }" class="real-analysis-map" role="application" :aria-label="panel.title + '真实地图'" />
    </figure>
  </div>
  <p class="analysis-map-caption">{{ view === 'gaps' ? '点击地图网格或区域排名查看缺口。' : '两幅地图同步缩放和平移；点击网格或下方明细查看结果。' }}</p>
</template>

<style scoped>
.analysis-layer-menu { margin-bottom: 10px; padding: 7px 10px; border: 1px solid var(--divider); border-radius: 10px; background: var(--card); }
.analysis-layer-menu summary { width: fit-content; min-height: 28px; padding: 4px 2px; cursor: pointer; color: var(--heading); font-size: 12px; font-weight: 650; }
.analysis-layer-options { display: flex; flex-wrap: wrap; gap: 6px; padding-top: 6px; }
.analysis-layer-options button { min-height: 36px; padding: 5px 9px; border: 1px solid var(--divider); border-radius: 8px; background: var(--card); color: var(--text); font-size: 12px; }
.analysis-layer-options button[aria-pressed=true] { border-color: var(--primary-strong); background: var(--primary); color: var(--on-accent); }
.real-analysis-maps { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.real-analysis-maps.single { grid-template-columns: 1fr; }
figure { margin: 0; min-width: 0; overflow: hidden; border: 1px solid var(--divider); border-radius: 6px; background: var(--surface-soft); }
figcaption { padding: 9px 10px; border-bottom: 1px solid var(--divider); color: var(--heading); font-size: 11px; font-weight: 600; }
.real-analysis-map { width: 100%; height: 340px; }
.analysis-map-caption { color: #718096; font-size: 10px; line-height: 1.6; margin: 7px 0; }
@media (max-width: 700px) { .real-analysis-maps { grid-template-columns: 1fr; } }
</style>
