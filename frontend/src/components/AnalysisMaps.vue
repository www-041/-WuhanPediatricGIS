<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from 'vue'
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
import { createEmpty, extend, isEmpty } from 'ol/extent'
import MouseWheelZoom from 'ol/interaction/MouseWheelZoom'
import { defaults as interactions } from 'ol/interaction/defaults'
import { platformModifierKeyOnly } from 'ol/events/condition'
import MapLocation from './MapLocation.vue'
import { fitShared, loadResearchExtents, type ResearchExtents, type ResearchLocation } from './researchMap'
import { statusColors } from '../api/spatialAnalysis'
import type { AnalysisView, SpatialResult } from '../api/spatialAnalysis'
import { referenceApi, type ReferenceStatus } from '../api/reference'

const props = defineProps<{ data: SpatialResult; view: AnalysisView; selectedId: string; focus?: { kind: 'grid' | 'region' | 'facility'; id: string } | null; reference?: ReferenceStatus | null }>()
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
let viewVersion: string | undefined
let regionLayer: VectorLayer<VectorSource> | undefined
let cameraTouched = false
const extents = shallowRef<ResearchExtents | null>(null)
const location = ref<ResearchLocation>('main')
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
  maps = []; gridLayers = []; regionLayer = undefined; sharedView = undefined; fitted = false
}
function resizeAndFit() {
  for (const map of maps) map.updateSize()
  if (fitted && cameraTouched || !maps.length || !sharedView) return
  const fallback = gridLayers.reduce((extent, layer) => {
    const layerExtent = layer.getSource()?.getExtent()
    return layerExtent && !isEmpty(layerExtent) ? extend(extent, layerExtent) : extent
  }, createEmpty())
  fitted = fitShared(sharedView, maps, extents.value?.[location.value] ?? fallback)
}
function locate(scope: ResearchLocation) {
  if (!extents.value?.[scope]) return
  location.value = scope
  cameraTouched = false
  fitShared(sharedView, maps, extents.value[scope], 260)
}
function focusOnSelection() {
  const focus = props.focus
  const view = sharedView
  if (!focus || !view) return
  if (focus.kind === 'facility') {
    const facility = props.data.selected_facilities.find(item => item.id === focus.id)
    if (facility) {
      cameraTouched = true
      view.animate({ center: facility.coordinates, zoom: Math.max(view.getZoom() ?? 12, 15), duration: 250 })
    }
    return
  }
  const source = focus.kind === 'region' ? regionLayer?.getSource() : gridLayers[0]?.getSource()
  const feature = source?.getFeatures().find(item => item.get(focus.kind === 'region' ? 'region_id' : 'grid_id') === focus.id)
  if (feature) {
    cameraTouched = true
    fitShared(view, maps, feature.getGeometry()?.getExtent(), 250, 16)
  }
}
function markManualZoom(event: MouseEvent) {
  if (event.target instanceof Element && event.target.closest('.ol-zoom')) cameraTouched = true
}
function markModifierWheel(event: WheelEvent) {
  if (event.ctrlKey || event.metaKey) cameraTouched = true
}
async function rebuild() {
  const generation = ++buildGeneration
  const sameVersion = viewVersion === props.data.version
  const camera = sameVersion && fitted ? { center: sharedView?.getCenter(), resolution: sharedView?.getResolution() } : null
  if (!sameVersion) { cameraTouched = false; location.value = 'main' }
  viewVersion = props.data.version
  dispose()
  await nextTick()
  if (!mounted || generation !== buildGeneration) return
  sharedView = new View({ projection: 'EPSG:3857', center: camera?.center, resolution: camera?.resolution })
  fitted = Boolean(camera?.center && camera.resolution)
  for (const panel of panels.value) {
    const target = targets.value[panel.column]
    if (!target) continue
    const features = format.readFeatures({ type: 'FeatureCollection', features: props.data.grids.map(g => ({ type: 'Feature', ...g })) }, { dataProjection: props.data.map_crs || 'EPSG:3857', featureProjection: 'EPSG:3857' })
    const gridLayer = new VectorLayer({ source: new VectorSource({ features }), zIndex: 2, style: feature => {
      const state = String(feature.get(panel.column))
      const selected = feature.get('grid_id') === props.selectedId
      return new Style({ fill: new Fill({ color: (statusColors[state] || statusColors.unknown) + (props.view === 'gaps' && state === 'covered' ? '56' : 'b8') }), stroke: new Stroke({ color: selected ? '#102c4c' : '#ffffffcc', width: selected ? 3 : 1 }) })
    } })
    const overlays = [registerLayer('basemap', createReferenceBasemap(() => {})), registerLayer('grid', gridLayer)]
    if (props.view === 'gaps') {
      const regions = format.readFeatures({ type: 'FeatureCollection', features: Object.entries(props.data.region_geometries).map(([id, geometry]) => ({ type: 'Feature', geometry, properties: { region_id: id } })) }, { dataProjection: props.data.map_crs || 'EPSG:3857', featureProjection: 'EPSG:3857' })
      regionLayer = new VectorLayer({ source: new VectorSource({ features: regions }), zIndex: 3,
        style: feature => new Style({ stroke: new Stroke({ color: '#843e52', width: props.focus?.kind === 'region'
          && props.focus.id === feature.get('region_id') ? 4 : 2, lineDash: [6, 4] }) }) })
      overlays.push(registerLayer('regions', regionLayer))
    }
    if (panel.column === 'optimization_class') {
      const facilities = props.data.selected_facilities.map(f => new Feature({ geometry: new Point(f.coordinates), facility_id: f.id }))
      overlays.push(registerLayer('recommended', new VectorLayer({ source: new VectorSource({ features: facilities }), zIndex: 5, style: feature => new Style({ image: new CircleStyle({ radius: 6, fill: new Fill({ color: '#173d66' }), stroke: new Stroke({ color: '#fff', width: 2 }) }), text: new Text({ text: String(feature.get('facility_id')), offsetY: -15, font: '600 11px sans-serif', fill: new Fill({ color: '#153552' }), stroke: new Stroke({ color: '#fff', width: 3 }) }) }) })))
    }
    const map = new OlMap({ target, view: sharedView, layers: overlays,
      interactions: interactions({ mouseWheelZoom: false }).extend([new MouseWheelZoom({ condition: platformModifierKeyOnly })]) })
    map.on('pointerdrag', () => { cameraTouched = true })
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
watch(() => props.focus, () => { regionLayer?.changed(); focusOnSelection() })
watch(referenceVersion, version => {
  contextSources = {}
  for (const name of contextLayerNames) {
    visible[name] = false
    delete contextState[name]
    layerGroups.get(name)?.forEach(layer => layer.setVisible(false))
  }
  extents.value = null
  if (version && props.reference?.counts.study_area) {
    void loadResearchExtents(version).then(result => {
      if (referenceVersion.value !== version) return
      extents.value = result
      if (!cameraTouched && location.value === 'main') {
        fitted = fitShared(sharedView, maps, result.main) || fitted
      }
    }).catch(() => { /* The displayed analysis grids remain available. */ })
  }
}, { immediate: true })
watch(() => props.selectedId, () => { for (const layer of gridLayers) layer.changed() })
onBeforeUnmount(() => { mounted = false; ++buildGeneration; dispose() })
</script>

<template>
  <div class="positioned-analysis-maps">
  <div class="analysis-map-tools">
  <MapLocation :extents="extents" @locate="locate" />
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
  </div>
  <div class="real-analysis-maps" :class="{ single: view === 'gaps' }">
    <figure v-for="panel in panels" :key="panel.column">
      <figcaption>{{ panel.title }}</figcaption>
      <div :ref="element => { targets[panel.column] = element as HTMLDivElement | null }" class="real-analysis-map" role="application" :aria-label="panel.title + '真实地图'" @click.capture="markManualZoom" @wheel.passive="markModifierWheel" />
    </figure>
  </div>
  </div>
</template>

<style scoped>
.positioned-analysis-maps { position: relative; }
.analysis-map-tools { position: absolute; z-index: 8; display: flex; align-items: flex-start; gap: 5px; top: 45px; right: 8px; }
.analysis-layer-menu { position: relative; }
.analysis-layer-menu summary { display: grid; min-height: 34px; padding: 0 10px; place-items: center; border: 1px solid var(--divider); border-radius: 7px; background: var(--card); cursor: pointer; list-style: none; color: var(--heading); font-size: 13px; }
.analysis-layer-options { position: absolute; right: 0; top: calc(100% + 4px); display: grid; min-width: 150px; gap: 4px; padding: 5px; border: 1px solid var(--divider); border-radius: 7px; background: var(--card); }
.analysis-layer-options button { min-height: 36px; padding: 5px 9px; border: 1px solid var(--divider); border-radius: 8px; background: var(--card); color: var(--text); font-size: 12px; }
.analysis-layer-options button[aria-pressed=true] { border-color: var(--primary-strong); background: var(--primary); color: var(--on-accent); }
.real-analysis-maps { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.real-analysis-maps.single { grid-template-columns: 1fr; }
figure { margin: 0; min-width: 0; overflow: hidden; border: 1px solid var(--divider); border-radius: 6px; background: var(--surface-soft); }
figcaption { padding: 9px 10px; border-bottom: 1px solid var(--divider); color: var(--heading); font-size: 13px; font-weight: 600; }
.real-analysis-map { width: 100%; height: clamp(300px, calc(100svh - 395px), 650px); }
@media (max-width: 700px) { .real-analysis-maps { grid-template-columns: 1fr; } }
</style>
