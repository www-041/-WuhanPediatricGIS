import { ApiError } from './client'
import type { Facility, GeoJsonCollection, ScenarioTime } from '../types/api'

export interface ReferenceStatus {
  state: 'ready' | 'pending' | 'partial'; data_label: string; is_synthetic: false; analysis_ready: false
  dataset_version?: string; message_zh: string; population_total?: number
  facility_statistics?: { out14: number; out21: number; extension_candidates: number }
  counts: Partial<Record<'facilities' | 'population' | 'roads' | 'study_area' | 'research_zone' | 'population_points_layer' | 'access_points' | 'access_lines', number>>
  integrated_assets?: string[]
  maps?: Array<{ map_id: string; dataset_version: string; source: string; owner: string; notes?: string; description?: string }>
}
async function request<T>(path: string): Promise<T> {
  let response: Response
  try { response = await fetch('/spatial-analysis/api/reference' + path) }
  catch { throw new ApiError('真实图层服务暂不可用，请检查本地服务。', 'REFERENCE_UNAVAILABLE', 0) }
  const data = await response.json().catch(() => ({ error: '图层服务返回错误' }))
  if (!response.ok) throw new ApiError(data.error || '真实图层读取失败', 'REFERENCE_ERROR', response.status)
  return data
}
export const referenceApi = {
  status: () => request<ReferenceStatus>(''),
  layer: (name: string) => request<GeoJsonCollection>('/layers/' + encodeURIComponent(name)),
  figureAssetUrl: (name: string) => '/spatial-analysis/api/reference/figure-assets/' + encodeURIComponent(name),
  figureUrl: (mapId: string) => '/spatial-analysis/api/reference/figures/' + encodeURIComponent(mapId),
  facilities: (params: { q: string; district: string; time: ScenarioTime }) => request<{ count: number; items: Facility[] }>('/facilities?' + new URLSearchParams(params)),
  facility: (id: string) => request<Facility>('/facilities/' + encodeURIComponent(id)),
}

// Keep only the current road resource. Failed requests can be retried.
let roads: { key: string; request: Promise<GeoJsonCollection> } | undefined
export function loadRoads(key: string, fetchRoads: () => Promise<GeoJsonCollection>) {
  if (roads?.key === key) return roads.request
  const pending = fetchRoads().catch(error => {
    if (roads?.request === pending) roads = undefined
    throw error
  })
  roads = { key, request: pending }
  return pending
}
