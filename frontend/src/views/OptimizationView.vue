<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { api, ApiError } from '../api/client'
import type { ComparisonResponse, DataMode, OptimizationLayer, OptimizationResponse } from '../types/api'
import OptimizationMaps from '../components/OptimizationMaps.vue'
import TrendChart from '../components/charts/TrendChart.vue'

const props = defineProps<{ mode: DataMode; isReady: boolean; dataVersion?: string | null; boundaryVersion?: string; trialReady?: boolean }>()
const emit = defineEmits<{ openTrial: [] }>()

const threshold = ref(3000)
const k = ref(1)
const busy = ref(false)
const error = ref('')
const layerError = ref('')
const comparisonLoading = ref(false)
const comparisonError = ref('')
const optimization = ref<OptimizationResponse | null>(null)
const layer = ref<OptimizationLayer | null>(null)
const compare = ref<ComparisonResponse | null>(null)
const focusedId = ref('')
const camera = ref<{ center: number[]; resolution: number } | null>(null)
const thresholds = [3000, 5000]
const kValues = [0, 1, 3, 5]
const number = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 1 })
let generation = 0
let defaultVersion: string | undefined

const fmt = (value: number | null | undefined) => value == null ? '—' : number.format(value)
const pct = (value: number | null | undefined) => value == null ? '—' : value.toFixed(2) + '%'
const summary = computed(() => optimization.value?.summary)
const delta = computed(() => summary.value?.baseline_rate == null || summary.value.optimized_rate == null
  ? null : summary.value.optimized_rate - summary.value.baseline_rate)
const scenarioRows = computed(() => {
  let previous: number | undefined
  return (compare.value?.scenarios ?? []).filter(row => row.analysis === 'optimization').sort((a, b) => a.k - b.k).map(row => {
    if (row.status !== 'complete') return { k: row.k, rate: null, gain: null, incremental: null, feasible: false }
    const gain = row.summary.newly_covered_population
    const incremental = previous === undefined ? null : gain - previous
    previous = gain
    return { k: row.k, rate: row.summary.optimized_rate, gain, incremental, feasible: true }
  })
})
const trend = computed(() => (compare.value?.scenarios ?? []).flatMap(row =>
  row.analysis === 'optimization' && row.status === 'complete' && row.summary.optimized_rate != null
    ? [{ k: row.k, population: row.summary.optimized_population, rate: row.summary.optimized_rate }] : [],
))
const features = computed(() => {
  const grids = new Map(optimization.value?.by_grid.map(grid => [grid.grid_id, grid]))
  return layer.value?.features.flatMap(feature => {
    const grid = grids.get(String(feature.properties.grid_id))
    return grid ? [{ ...feature, properties: { ...feature.properties, ...grid } }] : []
  }) ?? []
})

function clearResult() {
  ++generation
  busy.value = false
  error.value = ''
  layerError.value = ''
  comparisonLoading.value = false
  comparisonError.value = ''
  optimization.value = null
  layer.value = null
  compare.value = null
  focusedId.value = ''
}
function changeK(value: number) { if (value !== k.value) { k.value = value; clearResult() } }
function changeThreshold(value: number) { if (value !== threshold.value) { threshold.value = value; clearResult() } }
function friendlyError(value: unknown) {
  return value instanceof ApiError || value instanceof Error ? value.message : '分析服务暂不可用。'
}
async function run() {
  if (!props.isReady || busy.value) return
  clearResult()
  const current = generation
  const request = { mode: props.mode, time: '21:00' as const, threshold_m: threshold.value, k: k.value }
  busy.value = true
  try {
    const result = await api.solveOptimization(request)
    if (current !== generation) return
    if (result.mode !== request.mode || (props.dataVersion && result.dataset_version !== props.dataVersion)) {
      throw new Error('求解结果与当前数据版本不一致。')
    }
    optimization.value = result
    comparisonLoading.value = true
    void api.compareScenarios({ mode: request.mode, thresholds_m: [request.threshold_m], k_values: kValues })
      .then(comparison => {
        if (current !== generation) return
        if (comparison.dataset_version !== result.dataset_version || comparison.data_label !== result.data_label) {
          throw new Error('对比结果与当前数据版本不一致。')
        }
        compare.value = comparison
      })
      .catch(err => { if (current === generation) comparisonError.value = friendlyError(err) })
      .finally(() => { if (current === generation) comparisonLoading.value = false })
    try {
      const loaded = await api.getOptimizationLayer(request)
      if (current !== generation) return
      if (loaded.data_label !== result.data_label || loaded.dataset_version !== result.dataset_version
        || loaded.parameters.threshold_m !== request.threshold_m || loaded.parameters.k !== request.k) {
        throw new Error('图层与当前求解情景不一致。')
      }
      layer.value = loaded
    } catch (err) {
      if (current === generation) layerError.value = friendlyError(err)
    }
  } catch (err) {
    if (current === generation) error.value = friendlyError(err)
  } finally {
    if (current === generation) busy.value = false
  }
}
watch(() => [props.mode, props.dataVersion, props.isReady], () => {
  clearResult()
  camera.value = null
  if (props.mode !== 'real_validated' || !props.isReady || !props.dataVersion || props.dataVersion === defaultVersion) return
  defaultVersion = props.dataVersion
  if (threshold.value === 3000 && k.value === 1) void run()
}, { immediate: true })
onBeforeUnmount(() => { ++generation })
</script>

<template>
  <div class="optimization-page">
    <section class="optimization-toolbar" aria-label="优化参数">
      <strong>工作日 21:00 基线</strong>
      <div class="param-block">
        <span>路网距离</span>
        <div class="segmented" role="group" aria-label="优化路网距离">
          <button v-for="t in thresholds" :key="t" type="button" :disabled="busy" :aria-pressed="threshold === t" @click="changeThreshold(t)">{{ t / 1000 }} km</button>
        </div>
      </div>
      <div class="param-block">
        <span>延时机构上限 K</span>
        <div class="segmented" role="group" aria-label="延时机构上限 K">
          <button v-for="value in kValues" :key="value" type="button" :disabled="busy" :aria-pressed="k === value" @click="changeK(value)">K={{ value }}</button>
        </div>
      </div>
      <button class="button-primary run-btn" type="button" :disabled="!isReady || busy" @click="run">{{ busy ? '正在求解…' : '执行优化求解' }}</button>
      <button v-if="!isReady && trialReady" class="button-secondary" type="button" @click="emit('openTrial')">查看试算</button>
    </section>

    <section class="optimization-metrics" aria-label="核心优化指标">
      <article><span>现状覆盖率</span><strong>{{ pct(summary?.baseline_rate) }}</strong></article>
      <article><span>优化覆盖率</span><strong>{{ pct(summary?.optimized_rate) }}</strong><small v-if="delta != null">+{{ delta.toFixed(2) }} 个百分点</small></article>
      <article><span>新增覆盖儿童人口</span><strong>{{ fmt(summary?.newly_covered_population) }}</strong><small v-if="summary">人 · 估计</small></article>
    </section>

    <section class="optimization-card">
      <div class="card-heading"><h2>优化前后空间对比</h2><span v-if="optimization?.selected_facilities.length">推荐 {{ optimization.selected_facilities[0]?.name }}<template v-if="optimization.selected_facilities.length > 1"> 等 {{ optimization.selected_facilities.length }} 家</template></span><span>{{ threshold / 1000 }} km · K={{ k }}</span></div>
      <OptimizationMaps v-if="optimization && layer" :features="features" :selected-facilities="optimization.selected_facilities"
        :focus-id="focusedId" :boundary-version="boundaryVersion" :camera="camera" :mode="mode" time="21:00" @camera="camera = $event" @select="focusedId = $event" />
      <p v-else class="map-state" role="status">{{ busy ? '正在载入优化地图…' : error || layerError || (isReady ? '尚未求解' : '正式数据待接入') }}</p>
      <p v-if="(error || layerError) && layer" class="optimization-error" role="alert">{{ error || layerError }}</p>
    </section>

    <div class="optimization-detail">
      <section class="optimization-card">
        <div class="card-heading"><h2>不同 K 值收益</h2><span>{{ threshold / 1000 }} km · 人口估计值</span></div>
        <TrendChart v-if="trend.length" :points="trend" :active="k" />
        <table v-if="scenarioRows.length">
          <thead><tr><th scope="col">K</th><th scope="col">覆盖率</th><th scope="col">累计新增（人）</th><th scope="col">较上一方案（人）</th></tr></thead>
          <tbody><tr v-for="row in scenarioRows" :key="row.k" :class="{ current: k === row.k }">
            <th scope="row">{{ row.k }}</th><td><span class="rate-cell"><span v-if="row.rate != null" class="rate-track" aria-hidden="true"><i :style="{ width: row.rate + '%' }" /></span>{{ row.feasible ? pct(row.rate) : '不可行' }}</span></td><td>{{ fmt(row.gain) }}</td><td>{{ fmt(row.incremental) }}</td>
          </tr></tbody>
        </table>
        <p v-else class="panel-note">{{ comparisonLoading || busy ? '正在比较方案…' : comparisonError || '尚无对比结果' }}</p>
      </section>
      <section class="optimization-card">
        <div class="card-heading"><h2>推荐延时机构</h2><span v-if="optimization">{{ optimization.selected_facilities.length }} 家</span></div>
        <ul v-if="optimization?.selected_facilities.length" class="opt-facilities">
          <li v-for="facility in optimization.selected_facilities" :key="facility.facility_id">
            <button type="button" :class="{ current: focusedId === facility.facility_id }" @click="focusedId = focusedId === facility.facility_id ? '' : facility.facility_id">
              <strong>{{ facility.name }}</strong>
              <span>{{ facility.district || '行政区待核实' }} · 21:00 {{ facility.out21 === '1' ? '开放' : facility.out21 === '0' ? '未开放' : '未知' }} · 延时候选</span>
            </button>
          </li>
        </ul>
        <p v-else class="panel-note">{{ optimization ? '该方案未推荐延时机构' : '尚无推荐结果' }}</p>
      </section>
    </div>
  </div>
</template>

<style scoped>
.optimization-page { display: grid; gap: 12px; padding: 16px 20px 20px; }
.optimization-toolbar, .optimization-card, .optimization-metrics article { padding: 12px 14px; border: 1px solid var(--divider); border-radius: 10px; background: var(--card); }
.optimization-toolbar, .param-block, .segmented, .card-heading { display: flex; align-items: center; gap: 8px; }
.optimization-toolbar { flex-wrap: wrap; gap: 12px 20px; }
.param-block { font-size: 13px; }
.segmented { padding: 2px; gap: 2px; border: 1px solid var(--divider); border-radius: 8px; background: var(--surface-soft); }
.segmented button { min-height: 32px; min-width: 42px; padding: 0 8px; border: 0; border-radius: 6px; background: transparent; color: var(--text); }
.segmented button[aria-pressed=true] { background: var(--primary); color: var(--action); font-weight: 700; }
.run-btn { margin-left: auto; min-height: 38px; }
.optimization-metrics, .optimization-detail { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
.optimization-metrics span { display: block; color: var(--text-muted); font-size: 13px; }
.optimization-metrics strong { margin-right: 8px; color: var(--heading); font-size: 28px; font-variant-numeric: tabular-nums; }
.optimization-metrics small { color: var(--action); }
.card-heading { justify-content: space-between; margin-bottom: 10px; }.card-heading h2 { margin: 0; font-size: 16px; }.card-heading span { color: var(--text-muted); font-size: 13px; }
.optimization-detail { grid-template-columns: 1fr 1fr; }
.map-state { display: grid; min-height: 180px; place-items: center; margin: 0; background: var(--surface-soft); border-radius: 8px; color: var(--text-muted); }
.optimization-error { color: #a53432; }.panel-note { color: var(--text-muted); }
table { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; text-align: right; font-size: 13px; }
th, td { padding: 6px; border-bottom: 1px solid var(--divider); }th:first-child { text-align: left; }.current { background: var(--primary-soft); }
.opt-facilities { margin: 0; padding: 0; list-style: none; }.opt-facilities button { display: grid; width: 100%; gap: 4px; padding: 9px; text-align: left; border: 1px solid var(--divider); border-radius: 8px; background: var(--card); }
.opt-facilities button.current, .opt-facilities button:hover { background: var(--primary-soft); }.opt-facilities span { color: var(--text-muted); font-size: 12px; }
.optimization-card :deep(.optimization-map) { min-height: clamp(285px, 42svh, 560px); }
.rate-cell { display: flex; justify-content: flex-end; align-items: center; gap: 8px; }
.rate-track { display: block; width: clamp(30px, 8vw, 96px); height: 5px; background: var(--divider); border-radius: 4px; overflow: hidden; }
.rate-track i { display: block; height: 100%; background: var(--action); border-radius: 4px; }
</style>
