import type Feature from 'ol/Feature'
import type Geometry from 'ol/geom/Geometry'
import type Polygon from 'ol/geom/Polygon'
import type MultiPolygon from 'ol/geom/MultiPolygon'
import GeoJSON from 'ol/format/GeoJSON'
import { createEmpty, extend } from 'ol/extent'
import type { Extent } from 'ol/extent'
import type View from 'ol/View'
import type Map from 'ol/Map'
import { referenceApi } from '../api/reference'

export type ResearchLocation = 'main' | 'enclave' | 'all'
export type ResearchExtents = Record<ResearchLocation, Extent | undefined>

export function researchExtents(features: Feature<Geometry>[]): ResearchExtents {
  const polygons = features.flatMap(feature => {
    const geometry = feature.getGeometry()
    if (geometry?.getType() === 'MultiPolygon') return (geometry as MultiPolygon).getPolygons()
    return geometry?.getType() === 'Polygon' ? [geometry as Polygon] : []
  }).filter(polygon => polygon.getArea() > 0)
    .sort((a, b) => b.getArea() - a.getArea())
  if (!polygons.length) return { main: undefined, enclave: undefined, all: undefined }
  const union = (parts: Polygon[]) => parts.reduce((extent, part) => extend(extent, part.getExtent()), createEmpty())
  const [main, ...enclaves] = polygons
  return { main: main!.getExtent(), enclave: enclaves.length ? union(enclaves) : undefined, all: union(polygons) }
}

let boundary: { version: string; promise: Promise<ResearchExtents> } | undefined
export function loadResearchExtents(version: string) {
  if (boundary?.version === version) return boundary.promise
  const promise = referenceApi.layer('study_area').then(collection => {
    if (collection.dataset_version !== version) throw new Error('研究区边界版本不匹配。')
    return researchExtents(new GeoJSON().readFeatures(collection, { dataProjection: 'EPSG:4326', featureProjection: 'EPSG:3857' }))
  }).catch(error => {
    if (boundary?.promise === promise) boundary = undefined
    throw error
  })
  boundary = { version, promise }
  return promise
}

export function fitShared(view: View | undefined, maps: Map[], extent: Extent | undefined, duration = 0, maxZoom = 15) {
  if (!view || !extent || !maps.length || !extent.every(Number.isFinite)) return false
  const sizes = maps.map(map => map.getSize())
  if (sizes.some(size => !size?.[0] || !size[1])) return false
  const width = Math.min(...sizes.map(size => size![0]!))
  const height = Math.min(...sizes.map(size => size![1]!))
  view.cancelAnimations()
  view.fit(extent, { size: [width, height], padding: [32, 30, 32, 30], maxZoom, duration })
  return true
}
