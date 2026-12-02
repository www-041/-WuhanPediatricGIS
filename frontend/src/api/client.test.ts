import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, createApiClient } from './client'

afterEach(() => vi.unstubAllGlobals())

describe('typed API client', () => {
  it('sends the selected time and threshold to the backend', async () => {
    const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify({ summary: { covered_population: 180 } }), { status: 200 }))
    const api = createApiClient(fetcher as typeof fetch)
    const result = await api.calculateCoverage({ mode: 'synthetic_demo', time: '21:00', threshold_m: 3000 })
    expect(result.summary.covered_population).toBe(180)
    expect(fetcher).toHaveBeenCalledWith('/api/coverage/calculate', expect.objectContaining({
      method: 'POST',
      body: expect.stringContaining('"threshold_m":3000'),
    }))
  })

  it('sends only comparison contract fields', async () => {
    const fetcher = vi.fn().mockResolvedValue(new Response('{}', { status: 200 }))
    const params = { mode: 'synthetic_demo' as const, thresholds_m: [3000], k_values: [0, 1, 3, 5] }
    await createApiClient(fetcher as typeof fetch).compareScenarios(params)
    const [path, request] = fetcher.mock.calls[0]
    expect(path).toBe('/api/analysis/compare')
    expect(JSON.parse(request.body)).toEqual(params)
  })

  it('turns structured API failures into readable errors', async () => {
    const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: { code: 'REAL_DATA_NOT_ACCEPTED', message_zh: '真实数据待接入' } }), { status: 409 }))
    const api = createApiClient(fetcher as typeof fetch)
    await expect(api.getDataStatus('real_validated')).rejects.toMatchObject<Partial<ApiError>>({ code: 'REAL_DATA_NOT_ACCEPTED', message: '真实数据待接入' })
  })

  it('reports network failure without leaking a stack trace', async () => {
    const api = createApiClient(vi.fn().mockRejectedValue(new TypeError('offline')) as typeof fetch)
    await expect(api.getMeta()).rejects.toMatchObject({ message: expect.stringContaining('无法连接') })
  })
})
