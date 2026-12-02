import MVT from 'ol/format/MVT.js'
import VectorTileLayer from 'ol/layer/VectorTile.js'
import VectorTileSource from 'ol/source/VectorTile.js'
import { Fill, Stroke, Style, Text } from 'ol/style.js'
import type { StyleFunction } from 'ol/style/Style.js'

const polygon = (color: string, zIndex: number) => new Style({ fill: new Fill({ color }), zIndex })
const line = (color: string, width: number, zIndex: number) =>
  new Style({ stroke: new Stroke({ color, width }), zIndex })

const water = polygon('#abdce8', 2)
const park = polygon('#d7e9c6', 1)
const neighborhood = polygon('#e8e8e0', 1)
const hospitalGround = polygon('#eedfd9', 2)
const building = polygon('#dbded5', 3)
const stream = line('#abdce8', 1.3, 2)
const road = line('#fffefa', 1.2, 4)
const mainRoad = [line('#ddd4bb', 3.8, 5), line('#f8ecc5', 2.5, 6)]
const majorRoads = new Set(['motorway', 'trunk', 'primary', 'secondary'])
const greenLand = new Set(['forest', 'grass', 'park', 'wood', 'grassland', 'recreation_ground', 'meadow', 'scrub'])
const backgroundLand = new Set(['residential', 'commercial', 'industrial', 'retail'])
const shortbreadLayers = ['ocean', 'water_polygons', 'water_lines', 'land', 'sites', 'buildings', 'streets', 'place_labels', 'street_labels', 'water_polygons_labels']
const openMapTilesLayers = ['water', 'waterway', 'water_name', 'landcover', 'landuse', 'park', 'building', 'transportation', 'transportation_name', 'place', 'poi']
const openFreeMapAttribution = '<a href="https://openfreemap.org">OpenFreeMap</a> · <a href="https://openmaptiles.org">© OpenMapTiles</a> · <a href="https://www.openstreetmap.org/copyright">© OpenStreetMap</a>'
let tileTemplate: Promise<string> | undefined

function openFreeMapTiles() {
  tileTemplate ??= fetch('https://tiles.openfreemap.org/planet', { signal: AbortSignal.timeout(9000) })
    .then(async response => {
      if (!response.ok) throw new Error('OpenFreeMap TileJSON unavailable')
      const metadata = await response.json()
      const url = metadata.tiles?.[0]
      if (typeof url !== 'string' || !url.startsWith('https://tiles.openfreemap.org/')) {
        throw new Error('Invalid OpenFreeMap tile URL')
      }
      return url
    }).catch((error: unknown) => {
      tileTemplate = undefined
      throw error
    })
  return tileTemplate
}

const basemapStyle: StyleFunction = (feature, resolution) => {
  const layer = feature.get('layer')
  const kind = feature.get('kind') ?? feature.get('class')
  switch (layer) {
    case 'water':
    case 'ocean':
    case 'water_polygons':
      return water
    case 'waterway':
    case 'water_lines':
      return stream
    case 'land':
    case 'sites':
    case 'landcover':
    case 'landuse':
    case 'park':
      if (kind === 'hospital') return hospitalGround
      if (layer === 'park' || kind === 'wood' || kind === 'grass') return park
      if (greenLand.has(kind)) return park
      if (backgroundLand.has(kind)) return neighborhood
      return undefined
    case 'building':
    case 'buildings':
      return resolution < 12 ? building : undefined
    case 'transportation':
    case 'streets':
      if (majorRoads.has(kind)) return mainRoad
      return feature.get('rail') || kind === 'rail' || (resolution > 48 && kind !== 'tertiary') ? undefined : road
    case 'poi':
    case 'place':
    case 'transportation_name':
    case 'water_name':
    case 'place_labels':
    case 'water_polygons_labels':
    case 'street_labels': {
      const street = layer === 'street_labels' || layer === 'transportation_name'
      const place = layer === 'place_labels' || layer === 'place'
      if (street && resolution > 22) return undefined
      if (place && resolution > 55 && !['city', 'town', 'state_capital'].includes(kind)) return undefined
      if (layer === 'poi' && (resolution > 6 || !['hospital', 'clinic'].includes(kind))) return undefined
      const name = (feature.get('name:zh-Hans') || feature.get('name:zh') || feature.get('name')) as string | undefined
      if (!name) return undefined
      const size = place ? 14 : 12
      return new Style({
        zIndex: 7,
        text: new Text({
          text: name,
          font: `600 ${size}px "Microsoft YaHei", sans-serif`,
          placement: street ? 'line' : 'point',
          fill: new Fill({ color: layer === 'water_polygons_labels' || layer === 'water_name' ? '#315e6b' : '#4c5750' }),
          stroke: new Stroke({ color: '#fffefa', width: 3 }),
        }),
      })
    }
    default:
      return undefined
  }
}

export function createReferenceBasemap(onError: () => void) {
  const custom = import.meta.env.VITE_BASEMAP_MVT_URL
  const source = new VectorTileSource({
    format: new MVT({ layers: custom ? shortbreadLayers : openMapTilesLayers }),
    url: custom || undefined,
    attributions: custom ? '<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a>' : openFreeMapAttribution,
    attributionsCollapsible: false,
    maxZoom: 14,
    tileSize: 256,
  })
  source.on('tileloaderror', onError)
  if (!custom) void openFreeMapTiles().then(url => source.setUrl(url), onError)
  return new VectorTileLayer({
    source,
    style: basemapStyle,
    declutter: 'basemap',
    renderMode: 'vector',
  })
}
