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
