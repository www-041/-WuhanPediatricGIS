<script setup lang="ts">
import { computed, ref } from 'vue'
import { api, ApiError } from '../api/client'
import type { ComparisonResponse, DataMode, OptimizationLayer, OptimizationResponse } from '../types/api'
import EmptyState from '../components/ui/EmptyState.vue'
import LoadingState from '../components/ui/LoadingState.vue'
import StatusBadge from '../components/ui/StatusBadge.vue'
import OptimizationMaps from '../components/OptimizationMaps.vue'

const props = defineProps<{ mode: DataMode; isReady: boolean; trialReady?: boolean }>()
const emit = defineEmits<{ openTrial: [] }>()

const threshold = ref(3000)
const k = ref(1)
const busy = ref(false)
const error = ref('')
const optimization = ref<OptimizationResponse | null>(null)
const layer = ref<OptimizationLayer | null>(null)
const compare = ref<ComparisonResponse | null>(null)

const thresholds = [3000, 5000]
const kValues = [0, 1, 3, 5]

const fmt = (value: number | null | undefined) =>
  value == null ? null : new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 1 }).format(value)
const pct = (value: number | null | undefined) =>
  value == null ? null : `${Number(value).toFixed(1)}%`

const summary = computed(() => optimization.value?.summary)
const stillUncovered = computed(() =>
  optimization.value?.by_grid.filter(grid => grid.optimized_covered === false).reduce((sum, grid) => sum + grid.pop_0_14, 0) ?? null,
)
const unknownPopulation = computed(() =>
  optimization.value?.by_grid.filter(grid => grid.optimized_covered == null).reduce((sum, grid) => sum + grid.pop_0_14, 0) ?? null,
)

const scenarioRows = computed(() => {
  const rows = compare.value?.scenarios.filter(s => s.analysis === 'optimization') ?? []
  return rows.map(row => {
    if (row.analysis !== 'optimization') return null
    if (row.status === 'infeasible') return { k: row.k, status: 'infeasible' as const, rate: null }
    return { k: row.k, status: 'complete' as const, rate: row.summary.optimized_rate }
  }).filter((r): r is NonNullable<typeof r> => r !== null)
})
const maxRate = computed(() => Math.max(100, ...scenarioRows.value.map(r => r.rate ?? 0)))

function friendlyError(error: unknown) {
  return error instanceof ApiError ? error.message : '服务暂时不可用，请检查连接后重试。'
}

async function run() {
  if (!props.isReady || busy.value) return
  busy.value = true
  error.value = ''
  optimization.value = null
  layer.value = null
  compare.value = null
  const request = { mode: props.mode, time: '21:00' as const, threshold_m: threshold.value, k: k.value }
  try {
    optimization.value = await api.solveOptimization(request)
    layer.value = await api.getOptimizationLayer(request)
    try {
      const result = await api.compareScenarios({ mode: request.mode, thresholds_m: [request.threshold_m], k_values: kValues })
      if (result.dataset_version === optimization.value.dataset_version && result.data_label === optimization.value.data_label) {
        compare.value = result
      }
    } catch { compare.value = null }
  } catch (err) {
    optimization.value = null
    layer.value = null
    error.value = friendlyError(err)
  } finally {
    busy.value = false
  }
}

function changeK(value: number) { k.value = value; optimization.value = null; layer.value = null; compare.value = null }
function changeThreshold(value: number) { threshold.value = value; optimization.value = null; layer.value = null; compare.value = null }
</script>

<template>
  <div class="dashboard">
    <div class="dashboard-middle">
      <!-- 优化参数 -->
      <div class="panel-card">
        <p class="card-kicker">MCLP · Scenario</p>
        <h3 class="card-title">优化参数</h3>
        <div class="param-block">
          <span class="param-label">分析时段</span>
          <span class="param-static">工作日 21:00 · 夜间基线</span>
        </div>
        <div class="param-block">
          <span class="param-label">距离阈值</span>
          <div class="segmented">
            <button v-for="t in thresholds" :key="t" type="button" :disabled="busy" :class="{ active: threshold === t }" @click="changeThreshold(t)">{{ t / 1000 }} km</button>
          </div>
        </div>
        <div class="param-block">
          <span class="param-label">新增机构数 K</span>
          <div class="segmented">
            <button v-for="value in kValues" :key="value" type="button" :disabled="busy" :class="{ active: k === value }" @click="changeK(value)">K={{ value }}</button>
          </div>
        </div>
        <button class="btn btn-primary run-btn" type="button" :disabled="!isReady || busy" @click="run">
          {{ busy ? '正在求解…' : '执行优化求解' }}
        </button>
        <template v-if="!isReady">
          <p class="availability-note">正式优化须通过道路距离矩阵与机构资格验收。</p>
          <button v-if="trialReady" class="btn btn-secondary run-btn" type="button" @click="emit('openTrial')">查看基于真实数据的优化试算</button>
        </template>
      </div>

      <!-- 核心指标 -->
      <div v-if="optimization" class="panel-card">
        <div class="card-head">
          <div><p class="card-kicker">Metrics</p><h3 class="card-title">核心优化指标</h3></div>
          <StatusBadge v-if="mode === 'synthetic_demo'" variant="synthetic" label="TEST" />
        </div>
        <div class="metric-grid-2">
          <div class="mini-stat"><span>优化前覆盖率</span><strong>{{ pct(summary?.baseline_rate) ?? '待接入' }}</strong></div>
          <div class="mini-stat"><span>优化后覆盖率</span><strong>{{ pct(summary?.optimized_rate) ?? '待接入' }}</strong></div>
          <div class="mini-stat"><span>新增覆盖人口</span><strong>{{ fmt(summary?.newly_covered_population) ?? '待接入' }}</strong><small>人</small></div>
          <div class="mini-stat"><span>仍未覆盖人口</span><strong>{{ fmt(stillUncovered) ?? '待接入' }}</strong><small>人</small></div>
        </div>
        <p v-if="unknownPopulation" class="result-note warning-note">另有 {{ fmt(unknownPopulation) }} 人覆盖关系未知，未计入「仍未覆盖」。</p>
      </div>

      <!-- 推荐机构 -->
      <div v-if="optimization" class="panel-card">
        <div class="card-head">
          <div><p class="card-kicker">Recommended</p><h3 class="card-title">推荐机构详情</h3></div>
          <span class="count-chip">{{ optimization.selected_facilities.length }} 家</span>
        </div>
        <div v-if="optimization.selected_facilities.length === 0" class="no-candidates">K=0，保持现状覆盖，无新增推荐机构。</div>
        <ul v-else class="recommended-list">
          <li v-for="(facility, index) in optimization.selected_facilities" :key="facility.facility_id">
            <span class="rec-rank">{{ String(index + 1).padStart(2, '0') }}</span>
            <span class="rec-copy"><strong>{{ facility.name }}</strong><small>{{ facility.facility_id }} · {{ facility.district || '行政区待补充' }}</small></span>
          </li>
        </ul>
        <p class="result-note">模型输出的规划情景，不代表机构已同意延时。等价最优解可能存在。</p>
      </div>

      <!-- 场景对比 -->
      <div class="panel-card">
        <div class="card-head">
          <div><p class="card-kicker">Comparison</p><h3 class="card-title">不同 K 值对比</h3></div>
          <span class="count-chip">{{ threshold / 1000 }} km</span>
        </div>
        <div v-if="scenarioRows.length" class="compare-bars">
          <div v-for="row in scenarioRows" :key="row.k" class="compare-bar-row">
            <span class="compare-label">K={{ row.k }}</span>
            <div class="compare-track"><div class="compare-fill" :class="{ infeasible: row.status === 'infeasible' }" :style="{ width: `${(row.rate ?? 0) / maxRate * 100}%` }" /></div>
            <span class="compare-value">{{ row.status === 'infeasible' ? '不可行' : pct(row.rate) }}</span>
          </div>
        </div>
        <EmptyState v-else icon="▥" title="暂无对比数据" description="运行一次优化后展示 K=0/1/3/5 覆盖率对比。" />
      </div>
    </div>

    <!-- 地图区 -->
    <section class="dashboard-map">
      <div class="map-toolbar">
        <span class="map-heading-icon">✣</span>
        <div><strong>优化前后空间对比</strong><small>{{ mode === 'synthetic_demo' ? '合成测试 · 不对应真实位置' : '基线 vs MCLP 优化结果' }}</small></div>
      </div>
      <div class="opt-map-stage">
        <template v-if="optimization && layer">
          <OptimizationMaps :features="layer.features" :selected-facilities="optimization.selected_facilities" :mode="mode" time="21:00" />
        </template>
        <div v-else-if="busy" class="map-empty"><LoadingState label="正在求解 MCLP 最大覆盖选址…" /></div>
        <div v-else-if="error" class="map-empty"><EmptyState icon="!" title="优化请求未完成" :description="error" /></div>
        <div v-else class="map-empty"><EmptyState icon="✣" title="等待运行优化求解" :description="isReady ? '选择阈值与 K 值后运行。' : '正式数据待接入，不显示虚构优化收益。'" /></div>
      </div>
      <p v-if="optimization && layer" class="map-caption">{{ layer.geometry_source === 'population_grid' ? '人口网格面几何' : '人口需求点几何' }} · 新增覆盖人口不重复计入原有覆盖。</p>
    </section>
  </div>
</template>

<style scoped>
.panel-card { padding: 16px 18px; border: 1px solid var(--card-border); border-radius: 18px; background: var(--card); box-shadow: var(--shadow-sm); }
.card-kicker { margin: 0 0 4px; color: var(--kicker); font-size: 10px; font-weight: 700; letter-spacing: .12em; text-transform: uppercase; }
.card-title { margin: 0; color: var(--heading); font-size: 15px; font-weight: 700; }
.card-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 10px; margin-bottom: 12px; }

.param-block { display: flex; flex-direction: column; gap: 6px; margin-top: 13px; }
.param-label { color: var(--text-muted); font-size: 11px; font-weight: 600; }
.param-static { padding: 8px 12px; border: 1px solid var(--divider); border-radius: 10px; color: var(--text); background: var(--surface-soft); font-size: 12px; }
.segmented { display: inline-flex; gap: 4px; padding: 4px; border: 1px solid var(--divider); border-radius: 12px; background: var(--surface-soft); }
.segmented button { min-width: 44px; height: 30px; padding: 0 11px; border: 0; border-radius: 9px; color: var(--text-muted); background: transparent; font-size: 11px; font-weight: 600; }
.segmented button.active { color: var(--on-accent); background: var(--primary); }
.run-btn { width: 100%; margin-top: 16px; }
.availability-note { margin: 12px 0 0; padding: 9px 11px; border-radius: 9px; color: #8b6424; background: var(--orange-soft); font-size: 10px; line-height: 1.5; }

.metric-grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.mini-stat { padding: 12px 13px; border: 1px solid var(--card-border); border-radius: 14px; background: var(--card); }
.mini-stat span { display: block; margin-bottom: 6px; color: var(--text-muted); font-size: 10px; font-weight: 600; }
.mini-stat strong { color: var(--heading); font-size: 20px; font-weight: 700; letter-spacing: -.02em; font-variant-numeric: tabular-nums; }
.mini-stat small { margin-left: 3px; color: #a2aec0; font-size: 9px; font-weight: 500; }
.count-chip { padding: 4px 9px; border-radius: 7px; color: var(--on-accent); background: var(--primary-soft); font-size: 11px; font-weight: 700; }

.recommended-list { margin: 0; padding: 0; list-style: none; }
.recommended-list li { display: flex; align-items: center; gap: 11px; padding: 10px 0; border-bottom: 1px solid var(--surface-soft); }
.recommended-list li:last-child { border-bottom: 0; }
.rec-rank { display: grid; width: 26px; height: 26px; flex: 0 0 auto; place-items: center; border-radius: 8px; color: #8a6a20; background: var(--accent-yellow); font-size: 10px; font-weight: 700; }
.rec-copy { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.rec-copy strong { color: var(--heading); font-size: 12px; }
.rec-copy small { color: var(--text-muted); font-size: 10px; }
.no-candidates { padding: 13px; border-radius: 10px; color: var(--text-muted); background: var(--surface-soft); font-size: 11px; }
.result-note { margin: 10px 0 0; color: var(--text-muted); font-size: 10px; line-height: 1.6; }
.warning-note { padding: 8px 10px; border-radius: 8px; color: #8b6424; background: var(--orange-soft); }

.compare-bars { display: grid; gap: 11px; margin-top: 13px; }
.compare-bar-row { display: grid; grid-template-columns: 44px 1fr 66px; align-items: center; gap: 9px; }
.compare-label { color: var(--text); font-size: 11px; font-weight: 600; }
.compare-track { height: 18px; overflow: hidden; border-radius: 6px; background: var(--surface-soft); }
.compare-fill { height: 100%; border-radius: inherit; background: linear-gradient(90deg, var(--primary-strong), var(--primary)); transition: width .4s ease; }
.compare-fill.infeasible { background: var(--divider); }
.compare-value { color: var(--heading); font-size: 11px; font-weight: 700; text-align: right; }

.map-toolbar { position: absolute; z-index: 5; top: 14px; left: 14px; display: flex; align-items: center; gap: 9px; padding: 8px 12px; border: 1px solid var(--card-border); border-radius: 13px; background: rgba(255,255,255,.92); box-shadow: var(--shadow-sm); }
.map-heading-icon { display: grid; width: 24px; height: 24px; place-items: center; border-radius: 8px; color: var(--on-accent); background: var(--spring-highlight); font-size: 14px; }
.map-toolbar strong { color: var(--heading); font-size: 11px; }
.map-toolbar small { color: var(--text-muted); font-size: 9px; }
.map-toolbar div { display: flex; flex-direction: column; gap: 2px; }
.opt-map-stage { position: absolute; inset: 0; padding: 66px 16px 16px; overflow: auto; }
.map-empty { display: grid; height: 100%; place-items: center; }
.map-caption { position: absolute; z-index: 6; bottom: 14px; left: 14px; right: 14px; margin: 0; padding: 10px 13px; border: 1px solid var(--card-border); border-radius: 12px; color: var(--text-muted); background: rgba(255,255,255,.94); font-size: 11px; }
</style>
