<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import MapCanvas from './components/MapCanvas.vue'
import ScenarioControls from './components/ScenarioControls.vue'
import SpatialAnalysis from './components/SpatialAnalysis.vue'
import SidebarNav from './components/ui/SidebarNav.vue'
import TopBar from './components/ui/TopBar.vue'
import OverviewView from './views/OverviewView.vue'
import OptimizationView from './views/OptimizationView.vue'
import ResearchGalleryView from './views/ResearchGalleryView.vue'
import type { PageId } from './types/nav'
import type { AnalysisView } from './api/spatialAnalysis'
import { api, ApiError } from './api/client'
import { referenceApi } from './api/reference'
import { matchFacilities } from './api/facilitySearch'
import type { ReferenceStatus } from './api/reference'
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
const catalog = ref<Facility[]>([])
const suggestionsOpen = ref(false)
const activeSuggestion = ref(-1)
const facilityMessage = ref('')
const selectedFacility = ref<Facility | null>(null)
const selectedGrid = ref<Record<string, unknown> | null>(null)
const focusedFacility = ref<Facility | null>(null)
const coverage = ref<CoverageResponse | null>(null)
const optimization = ref<OptimizationResponse | null>(null)
const busy = ref(false)
const statusBusy = ref(false)
const errorMessage = ref('')
const infoMessage = ref('')
const analysisView = ref<AnalysisView | 'browse'>('browse')
const reference = ref<ReferenceStatus | null>(null)
const realAnalysisReady = ref(false)
const activePage = ref<PageId>('spatial')
const mapArea = ref<HTMLElement | null>(null)
let statusRequest = 0
let searchRequest = 0
let selectionRequest = 0
const steps = [
  { id: 'scenario-time', title: '选择情景', note: '日间与夜间' },
  { id: 'threshold', title: '设定参数', note: '路网阈值与 K 值' },
  { id: 'run-step', title: '运行分析', note: '覆盖与优化' },
  { id: 'result-step', title: '核查结果', note: '统计与数据来源' },
]
const activeStep = ref(steps[0]!.id)
const analysisTabs = [
  { id: 'browse', label: '地图浏览' }, { id: 'daynight', label: '昼夜对比' },
  { id: 'gaps', label: '夜间缺口' }, { id: 'optimization', label: '优化对比' },
] as const

const isReady = computed(() => status.value.mode === mode.value && status.value.state === 'ready')
const referenceReady = computed(() => mode.value === 'real_validated' && reference.value?.state === 'ready'
  && (!isReady.value || reference.value.dataset_version === status.value.dataset_version))
const useReference = computed(() => referenceReady.value && !isReady.value)
const canBrowse = computed(() => isReady.value || referenceReady.value)
const matches = computed(() => matchFacilities(catalog.value, searchText.value, districtText.value))
const suggestions = computed(() => searchText.value.trim() ? matches.value.slice(0, 8) : [])
const showSuggestions = computed(() => suggestionsOpen.value && suggestions.value.length > 0)
const selectedIds = computed(() => optimization.value?.summary.selected_facility_ids ?? [])
const mapTime = computed<ScenarioTime>(() => optimization.value ? '21:00' : time.value)
const modeTitle = computed(() => mode.value === 'synthetic_demo' ? '合成演示模式' : useReference.value ? '真实图层浏览' : '正式数据模式')
const availableCount = computed(() => facilities.value.filter((facility) => facility.currently_available === true).length)
const metaVersion = computed(() => typeof meta.value.version === 'string' ? meta.value.version : '')
const pageMeta = computed<{ title: string; crumb: string[] }>(() => ({
  overview: { title: '研究概览', crumb: ['研究概览'] },
  spatial: { title: '空间可达性分析', crumb: ['空间可达性分析'] },
  optimization: { title: '资源配置优化', crumb: ['资源配置优化'] },
  gallery: { title: '研究成果', crumb: ['研究成果'] },
}[activePage.value]))
const statusVariant = computed(() =>
  mode.value === 'synthetic_demo' ? 'synthetic'
    : status.value.state === 'ready' ? 'accepted'
      : status.value.state === 'invalid' ? 'failed' : 'pending',
)
const statusLabel = computed(() =>
  mode.value === 'synthetic_demo' ? '合成测试数据'
    : status.value.state === 'ready' ? '正式数据已验收'
      : referenceReady.value ? '真实图层已接入'
        : status.value.state === 'invalid' ? '数据加载失败' : '正式数据待验收',
)

const coverageStatusNames: Record<string, string> = { covered: '已覆盖', uncovered: '未覆盖', unknown: '未知' }
function gridCoverageText(props: Record<string, unknown>) {
  const status = props.coverage_status
  if (typeof status === 'string') return coverageStatusNames[status] ?? status
  const opt = props.optimized_covered
  if (typeof opt === 'boolean') return opt ? '优化后已覆盖' : '优化后仍未覆盖'
  const base = props.baseline_covered
  if (typeof base === 'boolean') return base ? '已覆盖' : '未覆盖'
  return '未知'
}
function gridPopulation(props: Record<string, unknown>) {
  return typeof props.pop_0_14 === 'number' ? props.pop_0_14 : null
}

function navigate(page: PageId) { activePage.value = page }
function openTrial(view: AnalysisView) {
  activePage.value = 'spatial'
  analysisView.value = view
}
function onModeChange(value: DataMode) { mode.value = value }
function clearFacility() {
  ++selectionRequest
  selectedFacility.value = null
  focusedFacility.value = null
}
function handleGridSelected(props: Record<string, unknown>) { clearFacility(); selectedGrid.value = props }
async function goToStep(id: string) {
  activeStep.value = id
  await nextTick()
  document.getElementById(id)?.focus()
}
function toggleFullscreen() {
  const el = mapArea.value
  if (!el) return
  if (document.fullscreenElement) void document.exitFullscreen()
  else void el.requestFullscreen?.()
}

async function refreshModeStatus() {
  const request = ++statusRequest, requestedMode = mode.value
  statusBusy.value = true
  errorMessage.value = ''
  try {
    const result = await api.getDataStatus(requestedMode)
    if (request === statusRequest) status.value = result
  } catch (error) {
    if (request !== statusRequest) return
    status.value = { mode: mode.value, state: 'invalid', data_label: mode.value === 'synthetic_demo' ? 'SYNTHETIC_TEST_ONLY' : 'UNVERIFIED_DATA', is_synthetic: mode.value === 'synthetic_demo', message_zh: '暂时无法读取数据状态', files: {}, layer_files: {} }
    errorMessage.value = friendlyError(error)
  } finally {
    if (request === statusRequest) statusBusy.value = false
  }
}

async function loadPageData() {
  const referenceRequest = referenceApi.status().then(value => { reference.value = value }).catch(() => { reference.value = null })
  try {
    meta.value = await api.getMeta()
  } catch (error) {
    errorMessage.value = friendlyError(error)
  }
  await refreshModeStatus()
  await referenceRequest
  if (canBrowse.value) await loadFacilities()
}

async function loadFacilities() {
  const request = ++searchRequest, requestedMode = mode.value
  const scenarioTime = time.value
  if (!canBrowse.value) {
    facilities.value = []
    return
  }
  try {
    const result = useReference.value
      ? await referenceApi.facilities({ q: '', district: '', time: scenarioTime })
      : await api.getFacilities({ mode: requestedMode, time: requestedMode === 'synthetic_demo' ? scenarioTime : undefined })
    if (request === searchRequest && requestedMode === mode.value) {
      catalog.value = useReference.value || requestedMode === 'synthetic_demo' ? result.items : result.items.map(facility => {
        const opening = scenarioTime === '14:00' ? facility.out14 : facility.out21
        return { ...facility, currently_available: opening === '1' ? true : opening === '0' ? false : null }
      })
      facilities.value = matches.value
      facilityMessage.value = ''
    }
  } catch (error) {
    if (request !== searchRequest || requestedMode !== mode.value) return
    facilities.value = []
    catalog.value = []
    facilityMessage.value = friendlyError(error)
  }
}

function openSuggestions() {
  suggestionsOpen.value = true
  activeSuggestion.value = -1
  facilityMessage.value = ''
}

function closeSuggestions() {
  suggestionsOpen.value = false
  activeSuggestion.value = -1
}

function moveSuggestion(direction: number) {
  const count = suggestions.value.length
  if (!count) return
  suggestionsOpen.value = true
  const current = activeSuggestion.value
  activeSuggestion.value = current < 0 ? (direction > 0 ? 0 : count - 1) : (current + direction + count) % count
}

function chooseSuggestion(facility: Facility) {
  searchText.value = facility.name
  closeSuggestions()
  facilities.value = matches.value
  return selectFacility(facility.facility_id, true)
}

async function searchFacilities() {
  if (!canBrowse.value) return
  const highlighted = showSuggestions.value ? suggestions.value[activeSuggestion.value] : undefined
  if (highlighted) return chooseSuggestion(highlighted)
  closeSuggestions()
  facilities.value = matches.value
  facilityMessage.value = facilities.value.length ? '' : '没有匹配的机构，请尝试其他名称或行政区。'
  const first = facilities.value[0]
  if (first && searchText.value.trim()) await selectFacility(first.facility_id, true)
  else clearFacility()
}

async function applyModeChange() {
  ++searchRequest
  coverage.value = null
  optimization.value = null
  facilities.value = []
  catalog.value = []
  closeSuggestions()
  clearFacility()
  selectedGrid.value = null
  infoMessage.value = ''
  await refreshModeStatus()
  await loadFacilities()
}

async function changeTime(value: ScenarioTime) {
  time.value = value
  coverage.value = null
  optimization.value = null
  infoMessage.value = '服务时段已切换，请重新运行分析。'
  await loadFacilities()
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
  analysisView.value = 'browse'
  busy.value = true
  errorMessage.value = ''
  infoMessage.value = ''
  try {
    coverage.value = await api.calculateCoverage({ mode: mode.value, time: time.value, threshold_m: threshold.value })
    optimization.value = null
    activeStep.value = 'result-step'
  } catch (error) {
    errorMessage.value = friendlyError(error)
  } finally {
    busy.value = false
  }
}

async function runOptimization() {
  if (!isReady.value || !validParameters.value || !Number.isInteger(k.value) || k.value < 0) return
  analysisView.value = 'browse'
  busy.value = true
  errorMessage.value = ''
  infoMessage.value = ''
  try {
    optimization.value = await api.solveOptimization({ mode: mode.value, time: '21:00', threshold_m: threshold.value, k: k.value })
    coverage.value = null
    activeStep.value = 'result-step'
  } catch (error) {
    optimization.value = null
    errorMessage.value = friendlyError(error)
  } finally {
    busy.value = false
  }
}

async function selectFacility(facilityId: string, revealMap = false) {
  const requestedMode = mode.value
  const request = ++selectionRequest
  selectedGrid.value = null
  analysisView.value = 'browse'
  try {
    const result = useReference.value ? await referenceApi.facility(facilityId) : await api.getFacility(facilityId, requestedMode)
    if (requestedMode !== mode.value || request !== selectionRequest) return
    selectedFacility.value = result
    focusedFacility.value = { ...result }
    facilityMessage.value = ''
    if (revealMap) {
      await nextTick()
      if (request === selectionRequest) mapArea.value?.scrollIntoView({ block: 'nearest' })
    }
  } catch (error) {
    if (requestedMode !== mode.value || request !== selectionRequest) return
    facilityMessage.value = friendlyError(error)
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
  <div class="app-frame">
    <SidebarNav :active="activePage" :status-variant="statusVariant" :status-label="statusLabel" @navigate="navigate" />
    <div class="app-main">
      <TopBar
        :title="pageMeta.title" :breadcrumb="pageMeta.crumb" :mode="mode" :state="status.state"
        :data-label="status.data_label" :version="status.dataset_version ?? undefined" :status-busy="statusBusy"
        :reference-version="referenceReady ? reference?.dataset_version : undefined"
        @update:mode="onModeChange"
      />

      <div v-if="mode === 'synthetic_demo'" class="synthetic-banner" role="status">
        <strong>SYNTHETIC_TEST_ONLY</strong><span>合成测试数据 · 抽象测试坐标 · 非武汉实况</span>
      </div>

      <main class="page-content">
        <!-- ==================== PAGE 02 空间可达性分析 ==================== -->
        <template v-if="activePage === 'spatial'">
          <div class="spatial-navigation">
            <nav class="analysis-nav-grid" aria-label="综合分析导航">
              <button v-for="item in analysisTabs" :key="item.id" type="button" :aria-pressed="analysisView === item.id"
                :class="{ active: analysisView === item.id }" @click="analysisView = item.id">{{ item.label }}</button>
            </nav>
            <nav v-show="analysisView === 'browse'" class="workflow" aria-label="分析流程">
              <button v-for="(step, index) in steps" :key="step.id" type="button" :aria-current="activeStep === step.id ? 'step' : undefined" @click="goToStep(step.id)">
                <span>{{ index + 1 }}</span><div><strong>{{ step.title }}</strong><small>{{ step.note }}</small></div>
              </button>
            </nav>
          </div>
          <div v-show="analysisView === 'browse'" class="dashboard spatial-dashboard">
            <div class="dashboard-middle">

              <!-- 机构查询 -->
              <div class="panel-card facility-panel">
                <div class="section-heading compact-heading">
                  <div><p class="eyebrow">机构目录</p><h2>医疗机构查询</h2></div>
                  <span class="count-pill">{{ canBrowse ? (showSuggestions ? matches.length : facilities.length) : '—' }}</span>
                </div>
                <form class="facility-filters" @submit.prevent="searchFacilities">
                  <label class="sr-only" for="facility-search">按机构名称搜索</label>
                  <div class="facility-autocomplete" @focusout="closeSuggestions">
                    <div class="search-form">
                      <input id="facility-search" v-model="searchText" placeholder="输入机构名称" :disabled="!canBrowse"
                        autocomplete="off" role="combobox" aria-autocomplete="list" aria-controls="facility-suggestions"
                        :aria-expanded="showSuggestions" :aria-activedescendant="showSuggestions && activeSuggestion >= 0 ? 'facility-option-' + activeSuggestion : undefined"
                        @focus="openSuggestions" @input="openSuggestions" @keydown.esc="closeSuggestions"
                        @keydown.down.prevent="moveSuggestion(1)" @keydown.up.prevent="moveSuggestion(-1)" />
                      <button type="submit" :disabled="!canBrowse" aria-label="搜索机构">查询</button>
                    </div>
                    <ul v-show="showSuggestions" id="facility-suggestions" class="facility-suggestions" role="listbox" aria-label="联想结果">
                      <li v-for="(facility, index) in suggestions" :id="'facility-option-' + index" :key="facility.facility_id"
                        role="option" :aria-selected="activeSuggestion === index" @pointerdown.prevent @click="chooseSuggestion(facility)">
                        <strong>{{ facility.name }}</strong><small>{{ facility.address || facility.district }}</small>
                      </li>
                    </ul>
                  </div>
                  <label class="sr-only" for="district-filter">按行政区筛选</label>
                  <input id="district-filter" v-model="districtText" class="district-filter" placeholder="行政区（可选）" :disabled="!canBrowse" />
                </form>
                <p v-if="facilityMessage" class="facility-message" role="status">{{ facilityMessage }}</p>
                <div class="facility-list-head"><span>{{ useReference ? '来源记录的时段开放机构' : '当前时段可用机构' }}</span><strong>{{ canBrowse ? availableCount : '—' }}</strong></div>
                <div v-if="!canBrowse" class="empty-list">
                  <span class="empty-mark">⌖</span>
                  <strong>{{ mode === 'synthetic_demo' ? '演示数据暂不可用' : '真实数据待接入' }}</strong>
                  <p>{{ status.message_zh }}</p>
                </div>
                <div v-else-if="facilities.length === 0 && !facilityMessage" class="empty-list small-empty"><p>没有匹配的机构</p></div>
                <div v-else class="facility-list">
                  <button v-for="facility in facilities" :key="facility.facility_id" type="button" class="facility-row" :class="{ selected: selectedFacility?.facility_id === facility.facility_id }" @click="selectFacility(facility.facility_id, true)">
                    <span class="facility-marker"></span>
                    <span class="facility-copy"><strong>{{ facility.name }}</strong><small>{{ facility.district || '行政区待补充' }} · {{ facility.facility_id }}</small></span>
                    <span class="row-chevron">›</span>
                  </button>
                </div>
              </div>

              <!-- 分析参数 -->
              <div class="panel-card panel-card-controls">
                <ScenarioControls v-show="analysisView === 'browse'"
                  :time="time" :threshold="threshold" :k="k" :disabled="!isReady" :busy="busy"
                  @update:time="changeTime" @update:threshold="changeThreshold" @update:k="changeK"
                  @run-coverage="runCoverage" @run-optimization="runOptimization"
                />
                <button v-if="useReference && realAnalysisReady" class="trial-action" type="button" @click="openTrial('daynight')">查看昼夜覆盖试算</button>
              </div>

            </div>
            <aside class="dashboard-inspector" aria-label="分析结果与数据状态">
              <!-- 分析结果 -->
              <div id="result-step" class="panel-card" tabindex="-1">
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

                <template v-else-if="useReference">
                  <div class="metric-card primary-metric"><span>儿童人口 · 栅格估计</span><strong>{{ formatNumber(reference?.population_total) }}<small>人</small></strong></div>
                  <div class="metric-grid"><div class="metric-card"><span>医疗机构</span><strong>{{ reference?.counts.facilities }}<small>家</small></strong></div><div class="metric-card"><span>有效人口网格</span><strong>{{ reference?.counts.population }}<small>个</small></strong></div></div>
                  <div class="total-population"><span>机动车道路段</span><strong>{{ formatNumber(reference?.counts.roads) }} 条</strong></div>
                  <p class="result-note">当前展示来源数据，人口网格为原栅格像元。研究区界、机构服务口径和道路网络仍需核验。</p>
                  <p class="result-note warning-note">{{ realAnalysisReady ? '昼夜对比、夜间缺口和优化对比已接入真实数据试算，请从上方切换查看。' : '覆盖率与优化结果待接入完整道路距离矩阵及同版本模型输出后计算。' }}</p>
                </template>
                <div v-else class="results-empty">
                  <span class="results-empty-icon">▤</span>
                  <strong>{{ isReady ? '等待运行分析' : '真实数据待接入' }}</strong>
                  <p>{{ isReady ? '选择服务时段与距离阈值，运行覆盖分析或资源优化。' : '当前不会显示推测的医院、人口或覆盖率。正式数据通过验收后可在此计算。' }}</p>
                  <div class="empty-metric-grid"><div><span>儿童总人口</span><b>待计算</b></div><div><span>已覆盖人口</span><b>待计算</b></div><div><span>未覆盖人口</span><b>待计算</b></div><div><span>覆盖率</span><b>待计算</b></div></div>
                </div>

                <div v-if="errorMessage" class="message-box error-box" role="alert"><strong>未能完成请求</strong><p>{{ errorMessage }}</p><button type="button" @click="errorMessage = ''">关闭</button></div>
                <div v-if="infoMessage" class="message-box info-box" role="status">{{ infoMessage }}</div>
              </div>

              <!-- 数据状态 -->
              <div class="panel-card">
                <div class="status-panel-title"><span class="status-shield">✓</span><strong>{{ modeTitle }}</strong><span :class="['state-label', isReady ? 'ready-state' : 'pending-state']">{{ isReady ? '就绪' : referenceReady ? '分析待核验' : '待接入' }}</span></div>
                <p class="status-desc">{{ useReference ? reference?.message_zh : status.message_zh }}</p>
                <div class="data-source-row"><span>医院与服务时间</span><b>{{ status.files.hospitals ? '已检测' : referenceReady ? '已显示 · 待核验' : '未接入' }}</b></div>
                <div class="data-source-row"><span>儿童人口需求点</span><b>{{ status.files.population ? '已检测' : referenceReady ? '人口网格已显示' : '未接入' }}</b></div>
                <div v-if="referenceReady" class="data-source-row"><span>机动车道路图层</span><b>已显示</b></div>
                <div class="data-source-row"><span>道路距离矩阵</span><b>{{ status.files.distance_matrix ? '已检测' : realAnalysisReady && mode === 'real_validated' ? '试算已接入 · 待核验' : '未接入' }}</b></div>
                <div v-if="mode === 'synthetic_demo'" class="synthetic-source-note">以上仅为 M1 合成夹具；地图几何为独立抽象测试图形。</div>
                <div v-if="status.validation && status.state === 'ready'" class="validation-caption"><span class="tiny-check">✓</span>数据校验通过 · {{ status.validation.is_complete ? '关系完整' : '存在待核实项' }}</div>
              </div>
            </aside>

            <!-- 地图区 -->
            <section ref="mapArea" class="dashboard-map" aria-label="地图分析区域">
              <div class="map-toolbar">
                <div class="map-heading"><span class="map-heading-icon">⌖</span><div><strong>空间分析视图</strong><small>{{ mode === 'synthetic_demo' ? '抽象测试区域 · 不对应真实地理位置' : referenceReady ? '真实医院、人口网格与机动车道路' : '真实专题图层待接入' }}</small></div></div>
                <span class="map-time-badge">{{ optimization ? '21:00 优化基线' : time + ' 服务情景' }}</span>
              </div>
              <MapCanvas
                :mode="mode" :data-ready="isReady" :reference-ready="referenceReady" :time="mapTime" :threshold="threshold" :active="analysisView === 'browse'"
                :reference-research-zone="referenceReady && Boolean(reference?.counts.research_zone)" :reference-demand-points="referenceReady && Boolean(reference?.counts.population_points_layer)"
                :reference-road-access="referenceReady && Boolean(reference?.counts.access_points && reference?.counts.access_lines)"
                :coverage-active="Boolean(coverage || optimization)" :selected-facility-ids="selectedIds"
                :focused-facility="focusedFacility" @facility-selected="selectFacility" @grid-selected="handleGridSelected"
              />
              <div class="map-float-tools">
                <button class="map-tool-btn" type="button" title="全屏查看" @click="toggleFullscreen">⛶</button>
              </div>
              <div v-if="selectedFacility || selectedGrid" class="map-float-detail">
                <div v-if="selectedGrid" class="detail-heading"><strong>人口网格 · {{ selectedGrid.grid_id }}</strong><button type="button" aria-label="关闭详情" @click="selectedGrid = null">×</button></div>
                <div v-if="selectedGrid" class="grid-detail-grid">
                  <span>儿童人口 <b>{{ formatNumber(gridPopulation(selectedGrid)) }} 人</b></span>
                  <span>覆盖状态 <b>{{ gridCoverageText(selectedGrid) }}</b></span>
                  <span v-if="selectedGrid.covering_facility_count != null">覆盖机构数 <b>{{ selectedGrid.covering_facility_count }}</b></span>
                </div>
                <p v-if="selectedGrid" class="detail-hint">网格覆盖关系来自路网距离模型结果；未知结果不视作未覆盖。</p>
                <div v-if="selectedFacility" class="facility-detail">
                  <div class="detail-heading"><strong>{{ selectedFacility.name }}</strong><button type="button" aria-label="关闭机构详情" @click="clearFacility">×</button></div>
                  <p class="detail-addr">{{ selectedFacility.address || '地址待数据组核验' }} · {{ selectedFacility.district || '行政区待补充' }}</p>
                  <div class="hours-grid"><span>14:00 <b>{{ selectedFacility.out14 === '1' ? '开放' : selectedFacility.out14 === '0' ? '未开放' : '未知' }}</b></span><span>21:00 <b>{{ selectedFacility.out21 === '1' ? '开放' : selectedFacility.out21 === '0' ? '未开放' : '未知' }}</b></span></div>
                  <small class="detail-tag">{{ selectedFacility.service_type }} · {{ useReference ? '服务口径待核验' : selectedFacility.data_label }}</small>
                </div>
              </div>
            </section>
          </div>

          <div v-show="analysisView !== 'browse'" class="spatial-full">
            <SpatialAnalysis :mode="mode" :view="analysisView === 'browse' ? 'daynight' : analysisView"
              :reference="referenceReady ? reference : null"
              @request-demo="mode = 'synthetic_demo'" @real-loaded="realAnalysisReady = true" />
          </div>
        </template>

        <!-- ==================== PAGE 01 研究概览 ==================== -->
        <OverviewView
          v-else-if="activePage === 'overview'"
          :mode="mode" :status="status" :reference="reference" :version="metaVersion"
          :is-ready="isReady" :reference-ready="referenceReady" :facilities="catalog" @navigate="navigate"
        />

        <!-- ==================== PAGE 03 资源配置优化 ==================== -->
        <OptimizationView v-else-if="activePage === 'optimization'" :key="mode" :mode="mode" :is-ready="isReady"
          :trial-ready="realAnalysisReady && mode === 'real_validated'" @open-trial="openTrial('optimization')" />

        <!-- ==================== PAGE 04 研究成果 ==================== -->
        <ResearchGalleryView v-else :reference="mode === 'real_validated' ? reference : null" />
      </main>

      <footer class="app-footer"><span>空间距离：源道路网络；计算口径见分析说明</span><span>{{ realAnalysisReady ? '真实数据试算可演示 · 正式结论待核验' : '正式研究结果待同版本模型成果接入' }}</span><span>本地课程项目 · {{ meta.version ? `v${meta.version}` : 'M2' }}</span></footer>
    </div>
  </div>
</template>

<style scoped>
/* ---- 页面外壳 ---- */
.app-frame { display: flex; min-height: 100vh; background: var(--bg); }
.app-main { flex: 1; min-width: 0; margin-left: 250px; display: flex; flex-direction: column; min-height: 100vh; }
.page-content { flex: 1; min-height: 0; display: flex; flex-direction: column; overflow-y: auto; }

/* ---- 综合分析切换 ---- */
.spatial-navigation { display: grid; gap: 10px; padding: 14px 18px 0; }
.analysis-nav-grid { display: flex; gap: 4px; padding: 5px; border: 1px solid var(--card-border); border-radius: 14px; background: var(--card); box-shadow: var(--shadow-sm); }
.analysis-nav-grid button { flex: 1; min-height: 44px; border: 0; border-radius: 10px; color: var(--text); background: transparent; font-size: 14px; font-weight: 650; }
.analysis-nav-grid button.active { color: var(--on-accent); background: var(--primary); }
.workflow { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 6px; padding: 6px; border-radius: 20px; background: var(--surface-soft); }
.workflow button { display: flex; align-items: center; gap: 9px; min-height: 52px; padding: 6px 10px; border: 0; border-radius: 13px; color: var(--heading); background: transparent; text-align: left; }
.workflow button:hover, .workflow button[aria-current] { background: var(--card); }
.workflow button > span { flex: 0 0 29px; height: 29px; display: grid; place-items: center; border-radius: 10px; background: var(--accent-green); font-weight: 750; }
.workflow button[aria-current] > span { background: var(--spring-highlight); }
.workflow small { display: block; color: var(--text-muted); font-size: 12px; }

/* ---- 中间面板卡片 ---- */
.panel-card { padding: 14px 16px; border: 1px solid var(--card-border); border-radius: var(--radius-lg); background: var(--card); box-shadow: var(--shadow-sm); }
.panel-card .section-heading { margin-bottom: 14px; }
.panel-card-controls { padding: 0; }
.panel-card-controls :deep(.scenario-controls) { padding: 16px 18px; }
.spatial-dashboard {
  grid-template-columns: minmax(230px, .95fr) minmax(370px, 2.55fr) minmax(225px, .9fr);
  grid-template-rows: auto 1fr;
  grid-template-areas: 'query map inspector' 'controls map inspector';
  align-items: start;
}
.spatial-dashboard > .dashboard-middle { display: contents; }
.spatial-dashboard .facility-panel { grid-area: query; }
.spatial-dashboard .panel-card-controls { grid-area: controls; }
.spatial-dashboard .dashboard-map { grid-area: map; height: clamp(540px, calc(100vh - 235px), 730px); scroll-margin-top: 112px; }
.dashboard-inspector { grid-area: inspector; display: grid; gap: 12px; min-width: 0; }
.facility-panel .facility-list { max-height: 154px; }
.spatial-dashboard .panel-card-controls :deep(.field-control) { min-height: 40px; font-size: 13px; }
.spatial-dashboard .panel-card-controls :deep(.field-label) { color: #47584d; font-size: 12px; }
.trial-action { min-height: 44px; margin: 0 18px 16px; padding: 0 13px; border: 0; border-radius: 11px; background: var(--primary); color: var(--on-accent); font-weight: 700; }
.facility-autocomplete { position: relative; min-width: 0; }
.facility-autocomplete .search-form, .facility-filters .district-filter { height: 44px; }
.facility-autocomplete .search-form input, .facility-filters .district-filter { font-size: 14px; }
.facility-autocomplete .search-form button { width: 58px; color: var(--on-accent); font-size: 14px; font-weight: 700; }
.facility-suggestions { position: absolute; z-index: 10; inset: calc(100% + 4px) 0 auto; max-height: 248px; margin: 0; padding: 5px; overflow: auto; border: 1px solid var(--card-border); border-radius: 12px; background: var(--card); box-shadow: var(--shadow-lg); list-style: none; }
.facility-suggestions li { display: grid; gap: 3px; min-height: 44px; padding: 7px 9px; border-radius: 8px; cursor: pointer; font-size: 14px; }
.facility-suggestions li:hover, .facility-suggestions li[aria-selected="true"] { background: var(--primary-soft); }
.facility-suggestions small, .facility-message { color: var(--text-muted); font-size: 12px; }
.facility-list :deep(.facility-row) { min-height: 44px; }
.facility-list :deep(.facility-copy strong) { font-size: 13px; }
.panel-card .primary-metric { background: var(--accent-blue); }
.panel-card .metric-grid .metric-card:nth-child(1) { background: var(--accent-green); }
.panel-card .metric-grid .metric-card:nth-child(2) { background: var(--accent-yellow); }
.status-desc { margin: 8px 0 11px; color: var(--text-muted); font-size: 11px; line-height: 1.5; }
.grid-detail-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.grid-detail-grid span { padding: 8px 10px; border-radius: 9px; color: var(--text-muted); background: var(--surface-soft); font-size: 11px; }
.grid-detail-grid b { color: var(--heading); font-weight: 600; }
.detail-addr { margin: 7px 0; color: var(--text); font-size: 11px; }
.detail-hint { margin: 8px 0 0; color: var(--text-muted); font-size: 10px; }
.detail-tag { display: block; margin-top: 8px; color: var(--text-muted); font-size: 10px; }

/* ---- 地图区浮动元素 ---- */
.map-toolbar { position: relative; z-index: 1; display: flex; justify-content: space-between; align-items: center; gap: 10px; padding: 12px; border: 0; background: var(--card); }
.map-heading { display: flex; align-items: center; gap: 8px; }
.map-heading-icon { display: grid; width: 24px; height: 24px; place-items: center; border-radius: 8px; color: var(--on-accent); background: var(--spring-highlight); font-size: 14px; }
.map-heading div { display: flex; flex-direction: column; gap: 2px; }
.map-heading strong { color: var(--heading); font-size: 15px; }
.map-heading small { color: var(--text-muted); font-size: 12px; }
.map-time-badge { padding: 5px 9px; border-radius: 8px; color: var(--on-accent); background: var(--primary-soft); font-size: 12px; font-weight: 650; white-space: nowrap; }
.map-float-tools { position: absolute; z-index: 5; top: 120px; left: 8px; right: auto; display: flex; flex-direction: column; gap: 6px; }
.map-tool-btn { display: grid; width: 38px; height: 38px; place-items: center; border: 1px solid var(--card-border); border-radius: 12px; color: #5b6d84; background: rgba(255,255,255,.92); box-shadow: var(--shadow-sm); font-size: 15px; cursor: pointer; }
.map-tool-btn:hover { transform: translateY(-1px); box-shadow: var(--shadow-md); }
.dashboard-map :deep(.map-layer-switcher) { top: 8px; right: 8px; }

.spatial-full { flex: 1; min-height: 0; display: flex; padding: 18px; }
.spatial-full :deep(.integrated-analysis) { flex: 1; min-width: 0; grid-column: auto; }
.spatial-full :deep(.spatial-main), .spatial-full :deep(.spatial-summary) { border: 1px solid var(--card-border); border-radius: var(--radius-lg); background: var(--card); }
.spatial-full :deep(.primary-metric) { background: var(--accent-blue); }
.spatial-full :deep(.metric-grid .metric-card:nth-child(1)) { background: var(--accent-green); }
.spatial-full :deep(.metric-grid .metric-card:nth-child(2)) { background: var(--accent-yellow); }
.spatial-full :deep(.source-scenario-label) { border: 0; border-radius: 12px; background: var(--primary-soft); color: var(--on-accent); font-size: 12px; }

@media (max-width: 1230px) {
  .spatial-dashboard {
    grid-template-columns: minmax(210px, 28%) minmax(0, 1fr);
    grid-template-areas: 'query map' 'controls map' 'inspector inspector';
  }
  .dashboard-inspector { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}

@media (max-width: 1100px) {
  .app-frame { flex-direction: column; }
  .app-main { margin-left: 0; }
}
@media (max-width: 650px) {
  .spatial-navigation { padding: 10px 10px 0; }
  .workflow { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .analysis-nav-grid button { padding: 0 2px; font-size: 13px; }
}
@media (max-width: 760px) {
  .spatial-dashboard { grid-template-columns: minmax(0, 1fr); grid-template-rows: auto; grid-template-areas: 'query' 'map' 'controls' 'inspector'; }
  .spatial-dashboard .dashboard-map { grid-row: map; height: min(540px, 64vh); }
  .dashboard-inspector { grid-template-columns: minmax(0, 1fr); }
}
</style>
