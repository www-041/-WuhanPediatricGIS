import { describe, expect, it } from 'vitest'
import type { SpatialResult } from '../api/spatialAnalysis'
import fixture from './fixtures/spatial-result.json'
import { dayNightResult, gapInterpretation, optimizationInterpretation, optimizationRows } from './analysisInsights'

const result = () => structuredClone(fixture) as unknown as SpatialResult

describe('analysis interpretation', () => {
  it('separates the percentage-point difference from the number losing night coverage', () => {
    const data = result()
    const details = dayNightResult(data)
    expect(details.dayRate).toBe(100)
    expect(details.nightRate).toBe(60)
    expect(details.interpretation).toContain('下降 40.00 个百分点')
    expect(details.interpretation).toContain('120 人从日间可达转为夜间未覆盖')
    expect(details.interpretation.length).toBeGreaterThanOrEqual(60)
    expect(details.interpretation.length).toBeLessThanOrEqual(100)
  })

  it('keeps unknown population distinct from confirmed gaps', () => {
    const data = result()
    data.regions = []
    data.region_summary.uncovered_population = 0
    data.region_summary.unknown_population = 15
    expect(gapInterpretation(data)).toContain('覆盖关系待核验')
    data.region_summary.uncovered_population = 25
    expect(gapInterpretation(data)).toContain('缺口区域排名尚待核对')
  })

  it('only describes decreasing marginal gain when normalized adjacent scenarios support it', () => {
    const data = result()
    data.k = 3
    const declining = optimizationRows([{ k: 3, population: 128, rate: 64 }, { k: 0, population: 100, rate: 50 }, { k: 1, population: 120, rate: 60 }])
    expect(declining.map(point => point.increment)).toEqual([null, 20, 8])
    expect(declining.map(point => point.perK)).toEqual([null, 20, 4])
    expect(optimizationInterpretation(data, declining)).toContain('边际收益逐段降低')
    const notDeclining = optimizationRows([{ k: 0, population: 100, rate: 50 }, { k: 1, population: 120, rate: 60 }, { k: 3, population: 185, rate: 92.5 }])
    expect(optimizationInterpretation(data, notDeclining)).not.toContain('边际收益逐段降低')
    data.k = 0
    expect(optimizationInterpretation(data, declining)).toContain('累计新增覆盖人口为零')
    expect(optimizationInterpretation(data, declining)).not.toContain('边际收益逐段降低')
  })
})
