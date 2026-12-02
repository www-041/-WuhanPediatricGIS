import type {
  ApiErrorPayload,
  ComparisonRequest,
  ComparisonResponse,
  CoverageResponse,
  DataMode,
  DataStatus,
  Facility,
  GeoJsonCollection,
  OptimizationLayer,
  OptimizationResponse,
  ScenarioTime,
} from '../types/api'

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly code: string,
    public readonly status: number,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

export interface AnalysisParameters {
  mode: DataMode
  time: ScenarioTime
  threshold_m: number
  day_type?: 'weekday'
  service?: 'outpatient_pediatrics'
}

export function createApiClient(fetcher: typeof fetch = fetch) {
  async function request<T>(path: string, init?: RequestInit): Promise<T> {
    let response: Response
    try {
      response = await fetcher(path, { ...init, headers: { Accept: 'application/json', ...init?.headers } })
    } catch {
      throw new ApiError('无法连接到分析服务，请确认后端已启动。', 'NETWORK_ERROR', 0)
    }
    const payload = await response.json().catch(() => ({})) as T & Partial<ApiErrorPayload>
    if (!response.ok) {
      const error = payload.error
      throw new ApiError(error?.message_zh || error?.message || `请求失败（${response.status}）`, error?.code || 'HTTP_ERROR', response.status)
    }
    return payload
  }

  const query = (params: Record<string, string | number | undefined>) => {
    const search = new URLSearchParams()
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== '') search.set(key, String(value))
    })
    return search.toString()
  }

  return {
    getMeta: () => request<Record<string, unknown>>('/api/meta'),
    getDataStatus: (mode: DataMode) => request<DataStatus>(`/api/data/status?${query({ mode })}`),
    getScenarios: () => request<Record<string, unknown>>('/api/scenarios'),
    getFacilities: (params: { mode: DataMode; q?: string; district?: string; time?: ScenarioTime }) =>
      request<{ mode: DataMode; data_label: string; is_synthetic: boolean; count: number; items: Facility[] }>(`/api/facilities?${query(params)}`),
    getFacility: (facilityId: string, mode: DataMode) => request<Facility>(`/api/facilities/${encodeURIComponent(facilityId)}?${query({ mode })}`),
    getLayer: (name: string, params: Record<string, string | number | undefined>) =>
      request<GeoJsonCollection>(`/api/layers/${name}?${query(params)}`),
    calculateCoverage: (params: AnalysisParameters) => request<CoverageResponse>('/api/coverage/calculate', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ day_type: 'weekday', service: 'outpatient_pediatrics', ...params }),
    }),
    solveOptimization: (params: AnalysisParameters & { k: number }) => request<OptimizationResponse>('/api/optimization/solve', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ day_type: 'weekday', service: 'outpatient_pediatrics', ...params }),
    }),
    getOptimizationLayer: (params: AnalysisParameters & { k: number }) => request<OptimizationLayer>('/api/layers/optimization', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ day_type: 'weekday', service: 'outpatient_pediatrics', ...params }),
    }),
    compareScenarios: (params: ComparisonRequest) => request<ComparisonResponse>('/api/analysis/compare', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ day_type: 'weekday', service: 'outpatient_pediatrics', ...params }),
    }),
  }
}

export const api = createApiClient()
