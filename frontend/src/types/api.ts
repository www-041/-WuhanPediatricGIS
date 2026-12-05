export type DataMode = 'real_validated' | 'synthetic_demo'
export type ScenarioTime = '14:00' | '21:00'

export interface ApiErrorPayload {
  error: { code: string; message: string; message_zh: string; details?: Array<{ field: string; reason: string }> }
}

export interface DataStatus {
  mode: DataMode
  state: 'ready' | 'pending' | 'invalid'
  data_label: string
  dataset_version?: string | null
  is_synthetic: boolean
  message_zh: string
  files: Record<string, boolean>
  layer_files: Record<string, boolean>
  validation?: { error_count: number; warning_count: number; is_complete: boolean } | null
}

export interface Facility {
  facility_id: string
  name: string
  district: string | null
  address?: string | null
  lon: number
  lat: number
  out14: string | null
  out21: string | null
  service_type: string
  service_time: string
  currently_available: boolean | null
  data_label: string
  is_synthetic: boolean
}

export interface GridCoverage {
  grid_id: string
  pop_0_14: number
  coverage_status?: 'covered' | 'uncovered' | 'unknown'
  covered?: boolean | null
  baseline_covered?: boolean
  optimized_covered?: boolean
  gained_coverage?: boolean
  nearest_open_facility_id?: string | null
  nearest_network_distance_m?: number | null
  covering_facility_count?: number
}

export interface CoverageSummary {
  scenario_time: ScenarioTime
  threshold_m: number
  total_population: number
  covered_population: number
  uncovered_population: number
  unknown_population?: number
  coverage_rate: number | null
  is_complete?: boolean
}

export interface CoverageResponse {
  parameters: { mode: DataMode; time: ScenarioTime; threshold_m: number }
  mode: DataMode
  dataset_version: string | null
  data_source: string
  data_label: string
  is_synthetic: boolean
  status: string
  summary: CoverageSummary
  by_grid: GridCoverage[]
  warnings: string[]
}

export interface OptimizationResponse {
  mode: DataMode
  dataset_version: string | null
  data_source: string
  data_label: string
  is_synthetic: boolean
  status: string
  summary: {
    k: number
    candidate_count: number
    selected_facility_ids: string[]
    baseline_population: number
    optimized_population: number
    newly_covered_population: number
    baseline_rate: number | null
    optimized_rate: number | null
    solver_status: string
  }
  selected_facilities: Facility[]
  by_grid: GridCoverage[]
  warnings: string[]
}

export interface GeoJsonFeature {
  type: 'Feature'
  geometry: { type: string; coordinates: unknown }
  properties: Record<string, unknown>
}

export interface GeoJsonCollection {
  type: 'FeatureCollection'
  mode?: DataMode
  dataset_version?: string | null
  data_label: string
  is_synthetic: boolean
  features: GeoJsonFeature[]
}

export interface ComparisonRequest {
  mode?: DataMode
  thresholds_m?: number[]
  k_values?: number[]
}

export type ComparisonScenario =
  | { analysis: 'coverage'; time: ScenarioTime; threshold_m: number; status: 'complete' | 'incomplete'; summary: CoverageSummary; by_grid: GridCoverage[] }
  | { analysis: 'optimization'; time: '21:00'; threshold_m: number; k: number; status: 'complete'; summary: OptimizationResponse['summary']; by_grid: GridCoverage[] }
  | { analysis: 'optimization'; time: '21:00'; threshold_m: number; k: number; status: 'infeasible'; candidate_count: number }

export interface ComparisonResponse {
  mode: DataMode
  dataset_version: string
  data_label: string
  day_type: 'weekday'
  service: 'outpatient_pediatrics'
  scenarios: ComparisonScenario[]
}

export interface OptimizationLayer extends GeoJsonCollection {
  geometry_source: 'population_grid' | 'population_points'
  selected_facility_ids: string[]
  parameters: { mode: DataMode; threshold_m: number; k: number; time: '21:00'; day_type: 'weekday'; service: string }
}
