import type { OptimizationTrendPoint, SpatialResult } from '../api/spatialAnalysis'

const population = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 1 })
const tolerance = 1e-8

export function populationText(value: number | null | undefined) {
  return value == null || !Number.isFinite(value) ? '—' : population.format(value) + ' 人'
}

export function coverageRate(covered: number | null | undefined, total: number) {
  return covered == null || !Number.isFinite(covered) || !Number.isFinite(total) || total <= 0
    ? null : covered / total * 100
}

export function rateText(rate: number | null) {
  return rate == null ? '—' : rate.toFixed(2) + '%'
}

export function dayNightResult(data: SpatialResult) {
  const day = data.coverage['14:00']
  const night = data.coverage['21:00']
  const dayRate = coverageRate(day.covered_population, day.total_population)
  const nightRate = coverageRate(night.covered_population, night.total_population)
  const difference = dayRate == null || nightRate == null ? null : dayRate - nightRate
  const lost = data.transitions.find(row => row.change === 'night_lost')?.population
  const direction = difference == null || Math.abs(difference) < tolerance
    ? '昼夜覆盖率相同' : `夜间覆盖率较日间${difference > 0 ? '下降' : '上升'} ${Math.abs(difference).toFixed(2)} 个百分点`
  const shift = lost == null ? '失去覆盖的人口尚待核对' : lost === 0 ? '未发现日间覆盖、夜间失去覆盖的人口'
    : `约 ${populationText(lost)}从日间可达转为夜间未覆盖`
  const room = !Number.isFinite(night.uncovered_population) ? '夜间未覆盖人口仍待核对。' : night.uncovered_population > 0
    ? `夜间仍有约 ${populationText(night.uncovered_population)}未覆盖，可优先评估这些网格的夜间门诊服务。`
    : '已确认的夜间未覆盖人口为零，可结合实际接诊情况持续观察。'
  const interpretation = difference == null
    ? `当前人口基数或覆盖统计不足，暂无法比较昼夜覆盖率。${shift}。`
    : `${direction}，${shift}。${room}`
  return { dayRate, nightRate, difference, interpretation }
}

export function rankedGaps(regions: SpatialResult['regions']) {
  return [...regions].sort((a, b) => b.uncovered_population - a.uncovered_population || a.rank - b.rank)
}

export function gapInterpretation(data: SpatialResult) {
  const top = rankedGaps(data.regions)[0]
  const unknown = data.region_summary.unknown_population
  if (!top || top.uncovered_population <= 0) {
    if (data.region_summary.uncovered_population > 0) return '当前有确认的未覆盖人口，缺口区域排名尚待核对。'
    return unknown > 0 ? '当前没有确认到缺口人口，仍有部分人口的覆盖关系待核验。' : '当前情景未识别出有未覆盖人口的缺口分组。'
  }
  const share = top.share_of_gap_pct == null ? '' : `，占已确认缺口人口的 ${rateText(top.share_of_gap_pct)}`
  return `${top.region_id} 的缺口人口最多，约 ${populationText(top.uncovered_population)}${share}，涉及 ${top.grid_count} 个网格。可优先评估该邻接分组的夜间服务。`
}

export function optimizationRows(points: OptimizationTrendPoint[]) {
  const ordered = [...points].filter(point => Number.isFinite(point.population) && Number.isFinite(point.rate))
    .sort((a, b) => a.k - b.k)
  return ordered.map((point, index) => {
    const previous = ordered[index - 1]
    const increment = previous ? point.population - previous.population : null
    return { ...point, previousK: previous?.k, increment,
      perK: previous && increment != null && point.k > previous.k ? increment / (point.k - previous.k) : null }
  })
}

export function optimizationInterpretation(data: SpatialResult, rows: ReturnType<typeof optimizationRows>) {
  const plan = data.optimization
  if (data.k === 0) return '当前为 K=0 夜间现状基线，延时机构上限为零，累计新增覆盖人口为零。'
  if (data.k == null || !plan) return '当前仅展示夜间基线。选择延时机构上限后可查看优化效益。'
  const gain = plan.newly_covered_population
  if (!Number.isFinite(gain)) return `K=${data.k} 的新增覆盖人口尚待核对，暂无法判断收益。`
  if (gain <= 0) return gain === 0 ? `K=${data.k} 时，模型结果未增加覆盖人口。`
    : `K=${data.k} 时，覆盖人口较基线减少 ${populationText(-gain)}，可核对当前情景结果。`
  const current = rows.find(row => row.k === data.k)
  const step = current?.increment == null ? ''
    : current.increment < 0
      ? `较 K=${current.previousK} 减少 ${populationText(-current.increment)}。`
      : `较 K=${current.previousK} 方案再增加 ${populationText(current.increment)}。`
  const rates = rows.slice(1).map(row => row.perK)
  const declining = rows[0]?.k === 0 && rates.length >= 2 && rates.every(
    (value, i) => value != null && value >= 0 && (i === 0 || value < rates[i - 1]! - tolerance),
  )
  const trend = declining ? '按每增加一单位延时机构上限折算，本组方案的边际收益逐段降低。' : ''
  return `K=${data.k} 时，较夜间基线累计新增覆盖约 ${populationText(gain)}。${step}${trend}`
}
