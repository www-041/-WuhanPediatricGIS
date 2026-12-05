<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import Map from 'ol/Map'
import View from 'ol/View'
import Feature from 'ol/Feature'
import Point from 'ol/geom/Point'
import GeoJSON from 'ol/format/GeoJSON'
import VectorLayer from 'ol/layer/Vector'
import { createReferenceBasemap } from './referenceBasemap'
import VectorSource from 'ol/source/Vector'
import { Fill, Stroke, Style, Circle as CircleStyle } from 'ol/style'
import { boundingExtent } from 'ol/extent'
import MouseWheelZoom from 'ol/interaction/MouseWheelZoom'
import { defaults as interactions } from 'ol/interaction/defaults'
import { platformModifierKeyOnly } from 'ol/events/condition'
import MapLocation from './MapLocation.vue'
import { fitShared, loadResearchExtents, type ResearchExtents, type ResearchLocation } from './researchMap'
import { fromLonLat } from 'ol/proj'
import type { Facility, GeoJsonFeature, ScenarioTime } from '../types/api'

const props = defineProps<{
  features: GeoJsonFeature[]
  selectedFacilities: Facility[]
  focusId?: string
  boundaryVersion?: string
  camera?: { center: number[]; resolution: number } | null
  mode: 'real_validated' | 'synthetic_demo'
  time: ScenarioTime
}>()

const emit = defineEmits<{ select: [id: string]; camera: [value: { center: number[]; resolution: number }] }>()
const extents = shallowRef<ResearchExtents | null>(null)
const location = ref<ResearchLocation>('main')
const targets = ref<Record<string, HTMLDivElement | null>>({})
let maps: Map[] = []
let gridLayers: VectorLayer<VectorSource>[] = []
let observer: ResizeObserver | undefined
let sharedView: View | undefined
let fitted = false
let mounted = false
let buildGeneration = 0
const format = new GeoJSON()

const green = '#1b9b84'
const orange = '#e69a29'
const red = '#c36c75'
const grey = '#adbac8'

const panels = [{ key: 'baseline', title: '优化前' }, { key: 'optimized', title: '优化后' }] as const

function gridStyle(panel: 'baseline' | 'optimized') {
  return (feature: import('ol/Feature.js').FeatureLike) => {
    const base = feature.get('baseline_covered')
    const opt = feature.get('optimized_covered')
    const gained = feature.get('gained_coverage')
    let color = grey
    if (panel === 'baseline') color = base === true ? green : base === false ? red : grey
    else if (opt === true) color = gained === true ? orange : green
    else if (opt === false) color = red
    return new Style({
      fill: new Fill({ color: color + 'b8' }),
      stroke: new Stroke({ color: '#ffffffcc', width: 1 }),
    })
  }
}

function dispose() {
  observer?.disconnect()
  observer = undefined
  for (const map of maps) { map.setTarget(undefined); map.dispose() }
  maps = []; gridLayers = []; sharedView = undefined; fitted = false
}

function resizeAndFit() {
  for (const map of maps) map.updateSize()
  if (fitted || !maps.length || !sharedView) return
  const sizes = maps.map(map => map.getSize())
  if (sizes.some(size => !size || !size[0] || !size[1])) return
  const geoms = props.features.map(f => f.geometry)
  const coords: number[][] = []
  for (const geom of geoms) {
    if (geom.type === 'Point') coords.push(geom.coordinates as number[])
    else if (geom.type === 'Polygon') coords.push(...(geom.coordinates as number[][][]).flat())
    else if (geom.type === 'MultiPolygon') coords.push(...(geom.coordinates as number[][][][]).flat(2))
  }
  for (const f of props.selectedFacilities) if (f.lon != null && f.lat != null) coords.push([f.lon, f.lat])
  if (!coords.length) return
  fitted = fitShared(sharedView, maps, extents.value?.[location.value] ?? boundingExtent(coords.map(coord => fromLonLat(coord))), 0)
}

function saveCamera() {
  const center = sharedView?.getCenter()
  const resolution = sharedView?.getResolution()
  if (center && resolution) emit('camera', { center: [...center], resolution })
}
function locate(scope: ResearchLocation) {
  location.value = scope
  fitShared(sharedView, maps, extents.value?.[scope], 250)
}
async function rebuild() {
  const generation = ++buildGeneration
  dispose()
  await nextTick()
  if (!mounted || generation !== buildGeneration) return
  if (props.boundaryVersion && props.mode === 'real_validated') {
    try { extents.value = await loadResearchExtents(props.boundaryVersion) } catch { extents.value = null }
    if (!mounted || generation !== buildGeneration) return
  }
  sharedView = new View({ projection: 'EPSG:3857', center: props.camera?.center, resolution: props.camera?.resolution })
  fitted = Boolean(props.camera)
  const dataProjection = 'EPSG:4326'
  for (const panel of panels) {
    const target = targets.value[panel.key]
    if (!target) continue
    const features = format.readFeatures({ type: 'FeatureCollection', features: props.features }, { dataProjection, featureProjection: 'EPSG:3857' })
    const gridLayer = new VectorLayer({ source: new VectorSource({ features }), style: gridStyle(panel.key) })
    const overlays: VectorLayer<VectorSource>[] = [gridLayer]
    if (panel.key === 'optimized' && props.selectedFacilities.length) {
      const selected = props.selectedFacilities
        .filter(f => f.lon != null && f.lat != null)
        .map(f => new Feature({ geometry: new Point(fromLonLat([f.lon, f.lat])), facility_id: f.facility_id, name: f.name }))
      overlays.push(new VectorLayer({
        source: new VectorSource({ features: selected }),
        style: new Style({ image: new CircleStyle({ radius: 7, fill: new Fill({ color: '#25495d' }), stroke: new Stroke({ color: '#fff', width: 2 }) }) }),
      }))
    }
    const basemap = props.mode === 'real_validated' ? [createReferenceBasemap(() => {})] : []
    const map = new Map({ target, view: sharedView, layers: [...basemap, ...overlays],
      interactions: interactions({ mouseWheelZoom: false }).extend([new MouseWheelZoom({ condition: platformModifierKeyOnly })]) })
    map.on('moveend', saveCamera)
    map.on('singleclick', event => {
      const id = map.forEachFeatureAtPixel(event.pixel, feature => feature.get('facility_id'), { hitTolerance: 5 })
      if (typeof id === 'string') emit('select', id)
    })
    maps.push(map); gridLayers.push(gridLayer)
  }
  observer = new ResizeObserver(resizeAndFit)
  for (const target of Object.values(targets.value)) if (target) observer.observe(target)
  resizeAndFit()
}

const focused = computed(() => props.selectedFacilities.find(facility => facility.facility_id === props.focusId))
watch(focused, facility => {
  if (facility?.lon != null && facility.lat != null) {
    sharedView?.animate({ center: fromLonLat([facility.lon, facility.lat]), zoom: Math.max(sharedView.getZoom() ?? 12, 15), duration: 300 })
  }
})
onMounted(() => { mounted = true; void rebuild() })
watch(() => [props.features, props.selectedFacilities, props.boundaryVersion], () => { if (mounted) void rebuild() })
onBeforeUnmount(() => { mounted = false; ++buildGeneration; dispose() })
</script>

<template>
  <div class="optimization-map-content">
    <div class="optimization-map-tools"><MapLocation :extents="extents" @locate="locate" /></div>
    <div class="optimization-maps">
      <figure v-for="panel in panels" :key="panel.key">
        <figcaption>{{ panel.title }}</figcaption>
        <div :ref="el => { targets[panel.key] = el as HTMLDivElement | null }" class="optimization-map" role="application" :aria-label="panel.title" />
      </figure>
    </div>
    <div class="optimization-legend">
      <span><i style="background:#1b9b84" />原有覆盖</span>
      <span><i style="background:#e69a29" />新增覆盖</span>
      <span><i style="background:#c36c75" />仍未覆盖</span>
      <span><i style="background:#adbac8" />未知</span>
      <span class="legend-facility"><i style="background:#25495d; border-radius:50%" />推荐延时机构</span>
      <strong v-if="focused">{{ focused.name }} · {{ focused.district ?? '行政区待核实' }}</strong>
    </div>
  </div>
</template>

<style scoped>
.optimization-map-content { position: relative; display: flex; flex: 1; flex-direction: column; gap: 12px; min-width: 0; }
.optimization-maps { display: grid; flex: 1 0 auto; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
figure { display: flex; flex-direction: column; margin: 0; min-width: 0; overflow: hidden; border: 1px solid var(--card-border); border-radius: var(--radius-md); background: var(--surface-soft); }
figcaption { padding: 10px 12px; border-bottom: 1px solid var(--divider); color: var(--heading); font-size: 12px; font-weight: 600; background: var(--card); }
.optimization-map { flex: 1; min-height: clamp(420px, 55svh, 800px); }
.optimization-legend { display: flex; flex-wrap: wrap; gap: 8px 16px; color: var(--text-muted); font-size: 11px; }
.optimization-legend span { display: inline-flex; align-items: center; gap: 6px; }
.optimization-legend i { width: 11px; height: 11px; border-radius: 3px; }
.legend-facility i { width: 9px; height: 9px; }
@media (max-width: 760px) {
  .optimization-maps { grid-template-columns: minmax(0, 1fr); }
  .optimization-map { min-height: clamp(290px, 49svh, 460px); }
}
.optimization-map-tools { position: absolute; z-index: 6; right: 8px; top: 43px; }
</style>
