<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import MapCanvas from './components/MapCanvas.vue'
import ScenarioControls from './components/ScenarioControls.vue'
import { api, ApiError } from './api/client'
import type { CoverageResponse, CoverageSummary, DataMode, DataStatus, Facility, OptimizationResponse, ScenarioTime } from './types/api'

const mode = ref<DataMode>('real_validated')
const status = ref<DataStatus>({ mode: 'real_validated', state: 'pending', data_label: 'UNVERIFIED_DATA', is_synthetic: false, message_zh: '正在检查正式数据状态', files: {}, layer_files: {} })
const meta = ref<Record<string, unknown>>({})
const time = ref<ScenarioTime>('14:00')
const threshold = ref(3000)
const k = ref(1)
const searchText = ref('')
const districtText = ref('')
const facilities = ref<Facility[]>([])
const selectedFacility = ref<Facility | null>(null)
const focusFacilityId = ref<string | null>(null)
const coverage = ref<CoverageResponse | null>(null)
const optimization = ref<OptimizationResponse | null>(null)
const busy = ref(false)
const statusBusy = ref(false)
const errorMessage = ref('')
const infoMessage = ref('')

const isReady = computed(() => status.value.state === 'ready')
const selectedIds = computed(() => optimization.value?.summary.selected_facility_ids ?? [])
const mapTime = computed<ScenarioTime>(() => optimization.value ? '21:00' : time.value)
const modeTitle = computed(() => mode.value === 'synthetic_demo' ? '合成演示模式' : '正式数据模式')
const availableCount = computed(() => facilities.value.filter((facility) => facility.currently_available === true).length)

async function refreshModeStatus() {
  statusBusy.value = true
  errorMessage.value = ''
  try {
    status.value = await api.getDataStatus(mode.value)
  } catch (error) {
    status.value = { mode: mode.value, state: 'invalid', data_label: mode.value === 'synthetic_demo' ? 'SYNTHETIC_TEST_ONLY' : 'UNVERIFIED_DATA', is_synthetic: mode.value === 'synthetic_demo', message_zh: '暂时无法读取数据状态', files: {}, layer_files: {} }
    errorMessage.value = friendlyError(error)
  } finally {
    statusBusy.value = false
  }
}

async function loadPageData() {
  try {
    meta.value = await api.getMeta()
  } catch (error) {
    errorMessage.value = friendlyError(error)
  }
  await refreshModeStatus()
  if (isReady.value) await searchFacilities()
}

async function searchFacilities() {
  if (!isReady.value) {
    facilities.value = []
    return
  }
  try {
    const result = await api.getFacilities({ mode: mode.value, q: searchText.value, district: districtText.value, time: time.value })
    facilities.value = result.items
  } catch (error) {
    facilities.value = []
    errorMessage.value = friendlyError(error)
  }
}

async function applyModeChange() {
  coverage.value = null
  optimization.value = null
  facilities.value = []
  selectedFacility.value = null
  focusFacilityId.value = null
  infoMessage.value = ''
  await refreshModeStatus()
  await searchFacilities()
}

async function changeTime(value: ScenarioTime) {
  time.value = value
  coverage.value = null
  optimization.value = null
  infoMessage.value = '服务时段已切换，请重新运行分析。'
  await searchFacilities()
}

function changeThreshold(value: number) {
  threshold.value = value
  coverage.value = null
  optimization.value = null
}

function changeK(value: number) {
  k.value = value
  optimization.value = null
}

async function runCoverage() {
  if (!isReady.value || !validParameters.value) return
  busy.value = true
  errorMessage.value = ''
  infoMessage.value = ''
  try {
    coverage.value = await api.calculateCoverage({ mode: mode.value, time: time.value, threshold_m: threshold.value })
    optimization.value = null
  } catch (error) {
    errorMessage.value = friendlyError(error)
  } finally {
    busy.value = false
  }
}

async function runOptimization() {
  if (!isReady.value || !validParameters.value || !Number.isInteger(k.value) || k.value < 0) return
  busy.value = true
  errorMessage.value = ''
  infoMessage.value = ''
  try {
    optimization.value = await api.solveOptimization({ mode: mode.value, time: '21:00', threshold_m: threshold.value, k: k.value })
    coverage.value = null
  } catch (error) {
    optimization.value = null
    errorMessage.value = friendlyError(error)
  } finally {
    busy.value = false
  }
}

async function selectFacility(facilityId: string) {
  focusFacilityId.value = facilityId
  try {
    selectedFacility.value = await api.getFacility(facilityId, mode.value)
  } catch (error) {
    errorMessage.value = friendlyError(error)
  }
}

function friendlyError(error: unknown) {
  return error instanceof ApiError ? error.message : '服务暂时不可用，请检查连接后重试。'
}

const validParameters = computed(() => Number.isFinite(threshold.value) && threshold.value >= 1 && threshold.value <= 50_000)

function formatNumber(value: number | null | undefined) {
  return value == null ? '待计算' : new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 1 }).format(value)
}

function formatPercent(value: CoverageSummary['coverage_rate'] | number | undefined) {
  return value == null ? '待计算' : `${Number(value).toFixed(1)}%`
}

watch(mode, () => void applyModeChange())
onMounted(() => void loadPageData())
</script>

<template>
  <main class="app-shell">
    <header class="topbar">
      <a class="brand-mark" href="#main" aria-label="系统首页">
        <span class="brand-glyph"><i></i><i></i><i></i></span>
      </a>
      <div class="brand-copy">
        <div class="brand-kicker">WUHAN PEDIATRIC GIS</div>
        <h1>儿科医疗服务时空可达性与资源配置辅助决策系统</h1>
      </div>
      <div class="header-context">
        <div class="context-item"><span class="context-label">研究范围</span><strong>待组内确认</strong></div>
        <div class="context-divider"></div>
        <div class="context-item version-context"><span class="context-label">数据版本</span><strong>{{ isReady ? (status.data_label === 'SYNTHETIC_TEST_ONLY' ? '测试夹具 · M1' : (meta.version ?? '已验收')) : '待接入' }}</strong></div>
      </div>
      <div class="mode-control">
        <label for="data-mode">数据模式</label>
        <select id="data-mode" v-model="mode" :disabled="statusBusy" aria-label="选择数据模式">
          <option value="real_validated">正式数据</option>
          <option value="synthetic_demo">合成演示</option>
        </select>
      </div>
      <div class="connection-indicator" :class="{ online: isReady, pending: !isReady }">
        <span></span>{{ isReady ? '数据已就绪' : '真实数据待接入' }}
      </div>
    </header>

    <div v-if="mode === 'synthetic_demo'" class="synthetic-banner" role="status">
      <strong>SYNTHETIC_TEST_ONLY</strong><span>合成测试数据 · 抽象测试坐标 · 非武汉实况</span>
    </div>

    <section id="main" class="workspace">
      <aside class="left-rail">
        <section class="search-panel">
          <div class="section-heading compact-heading">
            <div><p class="eyebrow">机构目录</p><h2>医疗机构查询</h2></div>
            <span class="count-pill">{{ isReady ? facilities.length : '—' }}</span>
          </div>
          <form class="search-form" @submit.prevent="searchFacilities">
            <label class="sr-only" for="facility-search">按机构名称搜索</label>
            <input id="facility-search" v-model="searchText" placeholder="输入机构名称" :disabled="!isReady" />
            <button type="submit" :disabled="!isReady" aria-label="搜索机构">⌕</button>
          </form>
          <label class="sr-only" for="district-filter">按行政区筛选</label>
          <input id="district-filter" v-model="districtText" class="district-filter" placeholder="行政区（可选）" :disabled="!isReady" @keyup.enter="searchFacilities" />
          <div class="facility-list-head"><span>当前时段可用机构</span><strong>{{ isReady ? availableCount : '—' }}</strong></div>
          <div v-if="!isReady" class="empty-list">
            <span class="empty-mark">⌖</span>
            <strong>{{ mode === 'synthetic_demo' ? '演示数据暂不可用' : '真实数据待接入' }}</strong>
            <p>{{ status.message_zh }}</p>
          </div>
          <div v-else-if="facilities.length === 0" class="empty-list small-empty"><p>没有匹配当前时段的机构</p></div>
          <div v-else class="facility-list">
            <button v-for="facility in facilities" :key="facility.facility_id" type="button" class="facility-row" :class="{ selected: selectedFacility?.facility_id === facility.facility_id }" @click="selectFacility(facility.facility_id)">
              <span class="facility-marker"></span>
              <span class="facility-copy"><strong>{{ facility.name }}</strong><small>{{ facility.district || '行政区待补充' }} · {{ facility.facility_id }}</small></span>
              <span class="row-chevron">›</span>
            </button>
          </div>
          <div v-if="selectedFacility" class="facility-detail">
            <div class="detail-heading"><strong>{{ selectedFacility.name }}</strong><button type="button" aria-label="关闭机构详情" @click="selectedFacility = null">×</button></div>
            <p>{{ selectedFacility.address || '地址待数据组核验' }}</p>
            <div class="hours-grid"><span>14:00 <b>{{ selectedFacility.out14 === '1' ? '开放' : selectedFacility.out14 === '0' ? '未开放' : '未知' }}</b></span><span>21:00 <b>{{ selectedFacility.out21 === '1' ? '开放' : selectedFacility.out21 === '0' ? '未开放' : '未知' }}</b></span></div>
            <small>{{ selectedFacility.service_type }} · {{ selectedFacility.data_label }}</small>
          </div>
        </section>

        <ScenarioControls
          :time="time" :threshold="threshold" :k="k" :disabled="!isReady" :busy="busy"
          @update:time="changeTime" @update:threshold="changeThreshold" @update:k="changeK"
          @run-coverage="runCoverage" @run-optimization="runOptimization"
        />

        <div v-if="status.validation && status.state === 'ready'" class="validation-caption">
          <span class="tiny-check">✓</span>数据校验通过 · {{ status.validation.is_complete ? '关系完整' : '存在待核实项' }}
        </div>
      </aside>

      <section class="map-column" aria-label="地图分析区域">
        <div class="map-toolbar">
          <div class="map-heading"><span class="map-heading-icon">⌖</span><div><strong>空间分析视图</strong><small>{{ mode === 'synthetic_demo' ? '抽象测试区域 · 不对应真实地理位置' : 'GeoJSON 地图图层待接入' }}</small></div></div>
          <div class="map-tools"><span class="map-time-badge">{{ optimization ? '21:00 优化基线' : time + ' 服务情景' }}</span><button type="button" title="地图操作说明" class="map-help">?</button></div>
        </div>
        <MapCanvas
          :mode="mode" :data-ready="isReady" :time="mapTime" :threshold="threshold"
          :coverage-active="Boolean(coverage || optimization)" :selected-facility-ids="selectedIds"
          :focus-facility-id="focusFacilityId" @facility-selected="selectFacility"
        />
        <div class="map-footer"><span><i class="legend-dot facility-legend"></i>医疗机构</span><span><i class="legend-dot covered-legend"></i>已覆盖网格</span><span><i class="legend-dot uncovered-legend"></i>未覆盖网格</span><span class="map-footer-right">路网距离由 GIS 分析提供</span></div>
      </section>

      <aside class="right-rail">
        <section class="results-panel">
          <div class="section-heading results-heading">
            <div><p class="eyebrow">分析结果</p><h2>{{ optimization ? '资源优化方案' : coverage ? '可达性评价' : '结果摘要' }}</h2></div>
            <span v-if="mode === 'synthetic_demo'" class="result-demo-mark">TEST ONLY</span>
          </div>
          <div v-if="mode === 'synthetic_demo'" class="result-synthetic-label">SYNTHETIC_TEST_ONLY · 合成测试结果</div>

          <template v-if="optimization">
            <div class="result-scenario"><span>工作日 21:00 · {{ optimization.summary.k }} 家候选</span><span class="optimal-pill">{{ optimization.summary.solver_status }}</span></div>
            <div class="metric-card primary-metric"><span>优化后覆盖人口</span><strong>{{ formatNumber(optimization.summary.optimized_population) }}<small>人</small></strong><div class="metric-foot"><span>基线 {{ formatNumber(optimization.summary.baseline_population) }}</span><span>{{ formatPercent(optimization.summary.optimized_rate) }}</span></div></div>
            <div class="metric-grid"><div class="metric-card"><span>新增覆盖人口</span><strong class="gain-value">+{{ formatNumber(optimization.summary.newly_covered_population) }}<small>人</small></strong></div><div class="metric-card"><span>基线覆盖率</span><strong>{{ formatPercent(optimization.summary.baseline_rate) }}</strong></div></div>
            <div class="candidate-section"><div class="subsection-title"><strong>建议评估的候选机构</strong><span>{{ optimization.selected_facilities.length }} 家</span></div>
              <div v-if="optimization.selected_facilities.length === 0" class="no-candidates">K=0，保持现状覆盖。</div>
              <button v-for="(facility, index) in optimization.selected_facilities" :key="facility.facility_id" type="button" class="candidate-row" @click="selectFacility(facility.facility_id)"><span class="candidate-rank">0{{ index + 1 }}</span><span><strong>{{ facility.name }}</strong><small>{{ facility.facility_id }} · 情景化候选</small></span><span class="candidate-chevron">›</span></button>
            </div>
            <p class="result-note">这是模型情景，不代表机构已同意延时或具备运营能力。等价最优解可能存在。</p>
          </template>

          <template v-else-if="coverage">
            <div class="result-scenario"><span>工作日 {{ coverage.summary.scenario_time }} · 阈值 {{ formatNumber(coverage.summary.threshold_m) }} 米</span><span class="complete-pill">{{ coverage.status === 'complete' ? '关系完整' : '有未知项' }}</span></div>
            <div class="metric-card primary-metric"><span>人口覆盖率</span><strong>{{ formatPercent(coverage.summary.coverage_rate) }}</strong><div class="coverage-bar"><i :style="{ width: `${coverage.summary.coverage_rate ?? 0}%` }"></i></div></div>
            <div class="metric-grid"><div class="metric-card"><span>已覆盖儿童人口</span><strong>{{ formatNumber(coverage.summary.covered_population) }}<small>人</small></strong></div><div class="metric-card"><span>未覆盖儿童人口</span><strong>{{ formatNumber(coverage.summary.uncovered_population) }}<small>人</small></strong></div></div>
            <div class="total-population">总儿童人口 <strong>{{ formatNumber(coverage.summary.total_population) }} 人</strong></div>
            <p v-if="coverage.summary.unknown_population" class="result-note warning-note">另有 {{ formatNumber(coverage.summary.unknown_population) }} 人对应的覆盖关系未知，结果不完整。</p>
          </template>

          <div v-else class="results-empty">
            <span class="results-empty-icon">▤</span>
            <strong>{{ isReady ? '等待运行分析' : '真实数据待接入' }}</strong>
            <p>{{ isReady ? '选择服务时段与距离阈值，运行覆盖分析或资源优化。' : '当前不会显示推测的医院、人口或覆盖率。正式数据通过验收后可在此计算。' }}</p>
            <div class="empty-metric-grid"><div><span>儿童总人口</span><b>待计算</b></div><div><span>已覆盖人口</span><b>待计算</b></div><div><span>未覆盖人口</span><b>待计算</b></div><div><span>覆盖率</span><b>待计算</b></div></div>
          </div>

          <div v-if="errorMessage" class="message-box error-box" role="alert"><strong>未能完成请求</strong><p>{{ errorMessage }}</p><button type="button" @click="errorMessage = ''">关闭</button></div>
          <div v-if="infoMessage" class="message-box info-box" role="status">{{ infoMessage }}</div>
        </section>

        <section class="data-status-panel">
          <div class="status-panel-title"><span class="status-shield">✓</span><strong>{{ modeTitle }}</strong><span :class="['state-label', isReady ? 'ready-state' : 'pending-state']">{{ isReady ? '就绪' : '待接入' }}</span></div>
          <p>{{ status.message_zh }}</p>
          <div class="data-source-row"><span>医院与服务时间</span><b>{{ status.files.hospitals ? '已检测' : '未接入' }}</b></div>
          <div class="data-source-row"><span>儿童人口需求点</span><b>{{ status.files.population ? '已检测' : '未接入' }}</b></div>
          <div class="data-source-row"><span>道路距离矩阵</span><b>{{ status.files.distance_matrix ? '已检测' : '未接入' }}</b></div>
          <div v-if="mode === 'synthetic_demo'" class="synthetic-source-note">以上仅为 M1 合成夹具；地图几何为独立抽象测试图形。</div>
        </section>
      </aside>
    </section>
    <footer class="app-footer"><span>空间距离：MapGIS 验收后的道路网络分析成果</span><span>当前版本不计算真实武汉研究结果</span><span>本地课程项目 · {{ meta.version ? `v${meta.version}` : 'M2' }}</span></footer>
  </main>
</template>
