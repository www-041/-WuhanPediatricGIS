import type { DataMode, CoverageSummary, OptimizationResponse } from '../types/api'

export type AnalysisView = 'daynight' | 'gaps' | 'optimization'
export type Point = [number, number]
export type AreaGeometry = { type: 'Polygon'; coordinates: Point[][] } | { type: 'MultiPolygon'; coordinates: Point[][][] }
export interface AnalysisGrid {
  geometry: AreaGeometry
  properties: {
    grid_id: string; pop_0_14: number; day_status: string; night_status: string
    day_night_change: string; optimization_class: string; region_id: string | null
  }
}
export interface GapRegion {
  region_id: string; rank: number; uncovered_population: number; share_of_gap_pct: number | null
  grid_count: number; grid_ids: string; area_km2: number
}
export interface OptimizationTrendPoint { k: number; population: number; rate: number }
export interface SpatialResult {
  loaded: true; revision: string; label: string; version: string; mode: 'synthetic' | 'review' | 'formal'
  threshold_m: number; k: number | null; adjacency: 'rook' | 'queen'
  options: { threshold_m: number; k_values: number[] }[]
  coverage: Record<'14:00' | '21:00', Pick<CoverageSummary, 'total_population' | 'covered_population' | 'uncovered_population' | 'unknown_population'>>
  optimization: Pick<OptimizationResponse['summary'], 'baseline_population' | 'optimized_population' | 'newly_covered_population'> | null
  optimization_trend?: OptimizationTrendPoint[]
  grids: AnalysisGrid[]; selected_facilities: { id: string; name?: string; district?: string; coordinates: Point }[]
  map_crs?: string
  scenario_scope?: {
    title: string; included_facility_count: number; excluded_facility_count: number; source_facility_count: number
    candidate_count: number; day_open_count: number; night_open_count: number; road_count: number
    model_pair_count: number; method: string; limitations: string[]; large_access_gap_count: number
  } | null
  regions: GapRegion[]; region_geometries: Record<string, AreaGeometry>
  region_summary: { region_count: number; uncovered_population: number; unknown_population: number }
  transitions: { change: string; grid_count: number; population: number }[]
}

export function matchesMode(result: SpatialResult, mode: DataMode) {
  return mode === 'synthetic_demo'
    ? result.mode === 'synthetic' && result.label === 'SYNTHETIC_TEST_ONLY'
    : (result.mode === 'formal' && result.label === 'REAL_VALIDATED') ||
      (result.mode === 'review' && result.label === 'REAL_SOURCE_SCENARIO' && Boolean(result.scenario_scope))
}

export function createSpatialClient(fetcher: typeof fetch = (...args) => fetch(...args)) {
  let token = ''
  async function post<T>(path: string, payload: unknown = {}): Promise<T> {
    try {
      if (!token) {
        const session = await fetcher('/spatial-analysis/api/session')
        if (!session.ok) throw new Error('综合分析服务暂不可用，请重新启动前端服务后重试。')
        token = (await session.json()).token
        if (!token) throw new Error('综合分析服务未就绪。')
      }
      const response = await fetcher('/spatial-analysis/api/' + path, {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Workbench-Token': token }, body: JSON.stringify(payload),
      })
      if (response.status === 403) token = ''
      const result = await response.json().catch(() => ({ error: '综合分析服务暂不可用，请重新启动前端服务后重试。' }))
      if (!response.ok) throw new Error(result.error || '分析操作未完成。')
      return result
    } catch (error) {
      if (error instanceof TypeError) throw new Error('无法连接综合分析服务，请重新启动前端服务后重试。')
      throw error
    }
  }
  return {
    demo: () => post<SpatialResult>('demo'),
    real: () => post<SpatialResult>('real'),
    import: (bundle: Record<string, unknown>) => post<SpatialResult>('import', bundle),
    select: (result: SpatialResult, threshold: number, k: number | null, adjacency: string) =>
      post<SpatialResult>('select', { threshold_m: threshold, k, adjacency, expected_revision: result.revision }),
    export: (result: SpatialResult) => post<{ download_url: string }>('export', { expected_revision: result.revision }),
  }
}
export const spatialApi = createSpatialClient()

export const statusNames: Record<string, string> = {
  covered: '已覆盖', uncovered: '未覆盖', unknown: '未知', baseline: '原有覆盖', gained: '新增覆盖',
  still_uncovered: '仍未覆盖', pending_input: '未接入', both_covered: '昼夜均覆盖', night_lost: '夜间失去覆盖',
  night_gained: '夜间增加覆盖', both_uncovered: '昼夜均未覆盖',
}
export const statusColors: Record<string, string> = {
  covered: '#1b9b84', uncovered: '#c36c75', unknown: '#adbac8', baseline: '#1b9b84', gained: '#e69a29',
  still_uncovered: '#c36c75', pending_input: '#d6dfe8',
}
export function points(geometry: AreaGeometry): Point[] {
  return geometry.type === 'Polygon' ? geometry.coordinates.flat() : geometry.coordinates.flat(2)
}
export function projection(result: SpatialResult) {
  const coordinates = result.grids.flatMap(g => points(g.geometry)).concat(result.selected_facilities.map(f => f.coordinates))
  // One extent for every panel, including facilities that appear only in the optimized panel.
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity
  for (const [x, y] of coordinates) { minX = Math.min(minX, x); maxX = Math.max(maxX, x); minY = Math.min(minY, y); maxY = Math.max(maxY, y) }
  const scale = Math.min(340 / (maxX - minX || 1), 250 / (maxY - minY || 1))
  return (p: Point): Point => [200 + (p[0] - (minX + maxX) / 2) * scale, 160 - (p[1] - (minY + maxY) / 2) * scale]
}
export function geometryPath(geometry: AreaGeometry, project: (point: Point) => Point) {
  const polygons = geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.coordinates
  return polygons.map(polygon => polygon.map(ring => ring.map((point, i) => `${i ? 'L' : 'M'}${project(point).join(',')}`).join(' ') + 'Z').join(' ')).join(' ')
}
