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
import type { AnalysisView, SpatialResult } from './api/spatialAnalysis'
import { api, ApiError } from './api/client'
import { referenceApi } from './api/reference'
import { matchFacilities } from './api/facilitySearch'
import type { ReferenceStatus } from './api/reference'
import type { CoverageResponse, CoverageSummary, DataMode, DataStatus, Facility, OptimizationResponse, ScenarioTime } from './types/api'

const mode = ref<DataMode>('real_validated')
const status = ref<DataStatus>({ mode: 'real_validated', state: 'pending', data_label: 'UNVERIFIED_DATA', is_synthetic: false, message_zh: '正在检查正式数据状态', files: {}, layer_files: {} })
const detailsDialog = ref<HTMLDialogElement | null>(null)
const analysisSource = ref<Pick<SpatialResult, 'version' | 'label' | 'scenario_scope'> | null>(null)
const time = ref<ScenarioTime>('14:00')
const threshold = ref(3000)
const k = ref(1)
const searchText = ref('')
const districtText = ref('')
const facilityLoading = ref(false)
const facilityLoaded = ref(false)
const facilityError = ref('')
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
const activePage = ref<PageId>('overview')
const mapArea = ref<HTMLElement | null>(null)
let calculationGeneration = 0
let defaultScenario = ''
let statusRequest = 0
let searchRequest = 0
let selectionRequest = 0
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
const facilities = computed(() => matches.value.map(facility => {
  const opening = time.value === '14:00' ? facility.out14 : facility.out21
  return { ...facility, currently_available: opening === '1' ? true : opening === '0' ? false : null }
}))
const suggestions = computed(() => searchText.value.trim() ? matches.value.slice(0, 8) : [])
const showSuggestions = computed(() => suggestionsOpen.value && suggestions.value.length > 0)
const selectedIds = computed(() => optimization.value?.summary.selected_facility_ids ?? [])
const mapTime = computed<ScenarioTime>(() => optimization.value ? '21:00' : time.value)
const modeTitle = computed(() => mode.value === 'synthetic_demo' ? '合成演示模式' : useReference.value ? '真实图层浏览' : '正式数据模式')
const availableCount = computed(() => facilities.value.filter((facility) => facility.currently_available === true).length)
const pageTitle = computed(() => ({
  overview: '研究概览', spatial: '空间可达性分析', optimization: '资源配置优化', gallery: '研究成果',
}[activePage.value]))
const dataVersion = computed(() => (status.value.mode === mode.value ? status.value.dataset_version : null) ?? (referenceReady.value ? reference.value?.dataset_version : null))
const currentAnalysisSource = computed(() => mode.value === 'real_validated'
  && analysisSource.value?.version === dataVersion.value ? analysisSource.value : null)
const verifiedFileCount = computed(() => Object.values(status.value.files).filter(Boolean).length)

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
  await Promise.all([refreshModeStatus(), referenceRequest])
}

async function loadFacilities() {
  const request = ++searchRequest, requestedMode = mode.value
  facilityError.value = ''
  facilityLoaded.value = false
  if (!canBrowse.value) {
    catalog.value = []
    facilityLoading.value = false
    return
  }
  facilityLoading.value = true
  try {
    const result = useReference.value
      ? await referenceApi.facilities({ q: '', district: '', time: '14:00' })
      : await api.getFacilities({ mode: requestedMode })
    if (request !== searchRequest || requestedMode !== mode.value) return
    catalog.value = result.items
    facilityLoaded.value = true
  } catch (error) {
    if (request !== searchRequest || requestedMode !== mode.value) return
    catalog.value = []
    facilityError.value = friendlyError(error)
  } finally {
    if (request === searchRequest) facilityLoading.value = false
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
  return selectFacility(facility.facility_id, true)
}

async function searchFacilities() {
  if (!facilityLoaded.value) return
  const highlighted = showSuggestions.value ? suggestions.value[activeSuggestion.value] : undefined
  if (highlighted) return chooseSuggestion(highlighted)
  closeSuggestions()
  facilityMessage.value = facilities.value.length ? '' : '没有匹配的机构，请尝试其他名称或行政区。'
  const first = facilities.value[0]
  if (first && searchText.value.trim()) await selectFacility(first.facility_id, true)
  else clearFacility()
}

async function applyModeChange() {
  ++searchRequest
  ++calculationGeneration
  busy.value = false
  defaultScenario = ''
  coverage.value = null
  optimization.value = null
  catalog.value = []
  closeSuggestions()
  clearFacility()
  selectedGrid.value = null
  infoMessage.value = ''
  await refreshModeStatus()
}

function changeTime(value: ScenarioTime) {
  ++calculationGeneration
  time.value = value
  coverage.value = null
  optimization.value = null
  infoMessage.value = ''
}

function changeThreshold(value: number) {
  ++calculationGeneration
  threshold.value = value
  coverage.value = null
  optimization.value = null
}

function changeK(value: number) {
  k.value = value
  optimization.value = null
}

async function runCoverage() {
  if (!isReady.value || !validParameters.value || busy.value) return
  analysisView.value = 'browse'
  const request = ++calculationGeneration
  busy.value = true
  errorMessage.value = ''
  infoMessage.value = ''
  try {
    const result = await api.calculateCoverage({ mode: mode.value, time: time.value, threshold_m: threshold.value })
    if (request !== calculationGeneration || (mode.value === 'real_validated' && result.dataset_version !== status.value.dataset_version)) return
    coverage.value = result
    optimization.value = null
  } catch (error) {
    if (request === calculationGeneration) errorMessage.value = friendlyError(error)
  } finally {
    if (request === calculationGeneration) busy.value = false
  }
}

async function runOptimization() {
  if (!isReady.value || !validParameters.value || busy.value || !Number.isInteger(k.value) || k.value < 0) return
  analysisView.value = 'browse'
  const request = ++calculationGeneration
  busy.value = true
  errorMessage.value = ''
  infoMessage.value = ''
  try {
    const result = await api.solveOptimization({ mode: mode.value, time: '21:00', threshold_m: threshold.value, k: k.value })
    if (request !== calculationGeneration || (mode.value === 'real_validated' && result.dataset_version !== status.value.dataset_version)) return
    optimization.value = result
    coverage.value = null
  } catch (error) {
    if (request === calculationGeneration) optimization.value = null
    if (request === calculationGeneration) errorMessage.value = friendlyError(error)
  } finally {
    if (request === calculationGeneration) busy.value = false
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
  return value == null ? '待计算' : `${Number(value).toFixed(2)}%`
}

watch(mode, () => void applyModeChange(), { flush: 'sync' })
watch(() => [mode.value, canBrowse.value, useReference.value, status.value.dataset_version,
  reference.value?.dataset_version], () => void loadFacilities())
watch(() => [activePage.value, analysisView.value, isReady.value, status.value.dataset_version], () => {
  const version = status.value.dataset_version
  if (coverage.value && coverage.value.dataset_version !== version && mode.value === 'real_validated') coverage.value = null
  if (optimization.value && optimization.value.dataset_version !== version && mode.value === 'real_validated') optimization.value = null
  if (activePage.value !== 'spatial' || analysisView.value !== 'browse' || mode.value !== 'real_validated'
    || !isReady.value || !version || defaultScenario === version) return
  defaultScenario = version
  if (!coverage.value && !optimization.value && time.value === '14:00' && threshold.value === 3000) void runCoverage()
})
onMounted(() => void loadPageData())
</script>

<template>
  <div class="app-frame">
    <SidebarNav :active="activePage" @navigate="navigate" @details="detailsDialog?.showModal()" />
    <div class="app-main">
      <TopBar
        :title="pageTitle" :mode="mode" :state="status.state" :status-busy="statusBusy"
        :reference-version="referenceReady ? reference?.dataset_version : undefined"
        @update:mode="onModeChange" @details="detailsDialog?.showModal()"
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
          </div>
          <div v-show="analysisView === 'browse'" class="dashboard spatial-dashboard">
            <div class="dashboard-middle">

              <!-- 分析参数 -->
              <div class="panel-card panel-card-controls">
                <ScenarioControls v-show="analysisView === 'browse'"
                  :time="time" :threshold="threshold" :k="k" :disabled="!isReady" :busy="busy"
                  @update:time="changeTime" @update:threshold="changeThreshold" @update:k="changeK"
                  @run-coverage="runCoverage" @run-optimization="runOptimization"
                />
                <button v-if="useReference && realAnalysisReady" class="trial-action" type="button" @click="openTrial('daynight')">查看昼夜覆盖试算</button>
              </div>


              <!-- 机构查询 -->
              <div class="panel-card facility-panel">
                <div class="section-heading compact-heading">
                  <h2>医疗机构</h2>
                  <span class="count-pill">{{ facilityLoaded ? facilities.length : '—' }}</span>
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
                <div class="facility-list-head"><span>{{ useReference ? '开放机构 · 来源记录' : '开放机构' }}</span><strong>{{ facilityLoaded ? availableCount : '—' }}</strong></div>
                <div v-if="facilityLoading || statusBusy && !facilityLoaded" class="empty-list" role="status">正在加载医疗机构…</div>
                <div v-else-if="facilityError" class="empty-list" role="alert">
                  <p>{{ facilityError }}</p><button type="button" class="button-secondary" @click="loadFacilities">重试</button>
                </div>
                <div v-else-if="!canBrowse" class="empty-list">
                  <span class="empty-mark">⌖</span>
                  <strong>{{ mode === 'synthetic_demo' ? '演示数据暂不可用' : '真实数据待接入' }}</strong>
                  <p>{{ status.message_zh }}</p>
                </div>
                <div v-else-if="facilities.length === 0 && !facilityMessage" class="empty-list small-empty"><p>没有匹配的机构</p></div>
                <div v-else class="facility-list">
                  <button v-for="facility in facilities" :key="facility.facility_id" type="button" class="facility-row" :class="{ selected: selectedFacility?.facility_id === facility.facility_id }" @click="selectFacility(facility.facility_id, true)">
                    <span class="facility-marker" :data-state="facility.currently_available === true ? 'open' : facility.currently_available === false ? 'closed' : 'unknown'"></span>
                    <span class="facility-copy"><strong :title="facility.name">{{ facility.name }}</strong><small>{{ facility.district || '行政区待补充' }} · {{ facility.facility_id }}</small></span>
                    <span class="row-chevron">›</span>
                  </button>
                </div>
              </div>


            </div>
            <aside class="dashboard-inspector" aria-label="分析结果与数据状态">
              <!-- 分析结果 -->
              <div id="result-step" class="panel-card" tabindex="-1">
                <div class="section-heading results-heading">
                  <h2>分析结果</h2>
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
                  <dl class="coverage-totals">
                    <div><dt>覆盖人口</dt><dd>{{ formatNumber(coverage.summary.covered_population) }} 人</dd></div>
                    <div><dt>未覆盖人口</dt><dd>{{ formatNumber(coverage.summary.uncovered_population) }} 人</dd></div>
                    <div><dt>总人口</dt><dd>{{ formatNumber(coverage.summary.total_population) }} 人</dd></div>
                  </dl>
                  <p v-if="coverage.summary.unknown_population" class="result-note warning-note">另有 {{ formatNumber(coverage.summary.unknown_population) }} 人对应的覆盖关系未知，结果不完整。</p>
                </template>

                <template v-else-if="useReference">
                  <div class="metric-card primary-metric"><span>儿童人口 · 栅格估计</span><strong>{{ formatNumber(reference?.population_total) }}<small>人</small></strong></div>
                  <div class="metric-grid"><div class="metric-card"><span>医疗机构</span><strong>{{ reference?.counts.facilities }}<small>家</small></strong></div><div class="metric-card"><span>有效人口网格</span><strong>{{ reference?.counts.population }}<small>个</small></strong></div></div>
                  <div class="total-population"><span>机动车道路段</span><strong>{{ formatNumber(reference?.counts.roads) }} 条</strong></div>
                  <p class="result-note">当前展示来源数据，人口网格为原栅格像元。研究区界、机构服务口径和道路网络仍需核验。</p>
                  <p class="result-note warning-note">{{ realAnalysisReady ? '昼夜对比、夜间缺口和优化对比已接入真实数据试算，请从上方切换查看。' : '覆盖率与优化结果待接入完整道路距离矩阵及同版本模型输出后计算。' }}</p>
                </template>
                <p v-else class="result-wait" role="status">{{ busy ? '正在计算覆盖结果…' : isReady ? '尚未运行分析' : status.message_zh }}</p>

                <div v-if="errorMessage" class="message-box error-box" role="alert"><strong>未能完成请求</strong><p>{{ errorMessage }}</p><button type="button" @click="errorMessage = ''">关闭</button></div>
                <div v-if="infoMessage" class="message-box info-box" role="status">{{ infoMessage }}</div>
              </div>

            </aside>

            <!-- 地图区 -->
            <section ref="mapArea" class="dashboard-map" aria-label="地图分析区域">
              <div class="map-toolbar">
                <div class="map-heading"><strong>医疗可达性地图</strong></div>
                <span class="map-time-badge">{{ optimization ? '21:00 优化基线' : time + ' 服务情景' }}</span>
              </div>
              <MapCanvas
                :mode="mode" :data-ready="isReady" :data-version="dataVersion" :reference-ready="referenceReady" :time="mapTime" :threshold="threshold" :active="analysisView === 'browse'"
                :reference-research-zone="referenceReady && Boolean(reference?.counts.research_zone)" :reference-demand-points="referenceReady && Boolean(reference?.counts.population_points_layer)"
                :reference-road-access="referenceReady && Boolean(reference?.counts.access_points && reference?.counts.access_lines)"
                :coverage-active="Boolean(coverage || optimization)" :selected-facility-ids="selectedIds"
                :focused-facility="focusedFacility" @facility-selected="selectFacility" @grid-selected="handleGridSelected"
              />
              <div v-if="selectedFacility || selectedGrid" class="map-float-detail">
                <div v-if="selectedGrid" class="detail-heading"><strong>人口网格 · {{ selectedGrid.grid_id }}</strong><button type="button" aria-label="关闭详情" @click="selectedGrid = null">×</button></div>
                <div v-if="selectedGrid" class="grid-detail-grid">
                  <span>儿童人口 <b>{{ formatNumber(gridPopulation(selectedGrid)) }} 人</b></span>
                  <span>覆盖状态 <b>{{ gridCoverageText(selectedGrid) }}</b></span>
                  <span v-if="selectedGrid.covering_facility_count != null">覆盖机构数 <b>{{ selectedGrid.covering_facility_count }}</b></span>
                </div>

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
            <SpatialAnalysis :active="analysisView !== 'browse'" :data-version="dataVersion" :mode="mode" :view="analysisView === 'browse' ? 'daynight' : analysisView"
              :reference="referenceReady ? reference : null"
              @source-changed="analysisSource = $event" @open-optimization="navigate('optimization')" @request-demo="mode = 'synthetic_demo'" @real-loaded="realAnalysisReady = true" />
          </div>
        </template>

        <!-- ==================== PAGE 01 研究概览 ==================== -->
        <OverviewView
          v-else-if="activePage === 'overview'"
          :mode="mode" :status="status" :reference="referenceReady ? reference : null"
          :is-ready="isReady" :reference-ready="referenceReady" :facilities="catalog" :facility-loading="facilityLoading" :facility-loaded="facilityLoaded" :facility-error="facilityError" @navigate="navigate"
        />

        <!-- ==================== PAGE 03 资源配置优化 ==================== -->
        <OptimizationView v-else-if="activePage === 'optimization'" :key="mode" :mode="mode" :is-ready="isReady" :data-version="dataVersion" :boundary-version="referenceReady ? reference?.dataset_version : undefined"
          :trial-ready="realAnalysisReady && mode === 'real_validated'" @open-trial="openTrial('optimization')" />

        <!-- ==================== PAGE 04 研究成果 ==================== -->
        <ResearchGalleryView v-else :reference="mode === 'real_validated' && (!isReady || reference?.dataset_version === status.dataset_version) ? reference : null" />
      </main>

      <dialog ref="detailsDialog" class="data-dialog" aria-labelledby="data-method-title">
        <header><h2 id="data-method-title">数据与方法</h2><form method="dialog"><button class="button-secondary">关闭</button></form></header>
        <div class="data-dialog-body">
          <h3>数据概况</h3>
          <dl>
            <div><dt>数据版本</dt><dd>{{ dataVersion ?? '待接入' }}</dd></div>
            <div><dt>数据模式</dt><dd>{{ modeTitle }} · {{ status.data_label }}</dd></div>
            <div><dt>验收状态</dt><dd>{{ status.message_zh }}</dd></div>
            <div><dt>医疗机构与人口网格</dt><dd>{{ referenceReady ? reference?.counts.facilities ?? '—' : facilityLoaded ? catalog.length : '—' }} 家机构 / {{ referenceReady ? reference?.counts.population ?? '—' : '—' }} 个网格</dd></div>
            <div><dt>核心数据文件</dt><dd>{{ verifiedFileCount }} / {{ Object.keys(status.files).length }} 项已检测；OD 矩阵{{ status.files.distance_matrix ? '已接入' : '待接入' }}</dd></div>
          </dl>
          <template v-if="mode === 'real_validated'">
            <h3>数据来源与范围</h3>
            <p>武昌区（含石洞街道飞地）及 5 公里路网外扩范围。医疗机构名录及普通儿科门诊时段来自供给组台账，儿童人口来自 WorldPop 年龄栅格，机动车道路来自 OpenStreetMap，行政边界来自研究区交付。</p>
            <h3>分析方法</h3>
            <p>工作日 14:00 与 21:00 普通儿科门诊采用人口加权覆盖评价，夜间延时配置采用 MCLP 最大覆盖模型。图件按交付清单标注来源。</p>
            <h3>研究局限</h3>
            <p>采用路网净距离，接入段单列。结果表示潜在服务覆盖，未充分纳入机构容量、实时拥堵与分龄收治资格；推荐机构须另行核实运营可行性。</p>
            <details class="technical-provenance">
              <summary>技术详情与数据溯源</summary>
              <dl>
                <div><dt>OD 计算</dt><dd>交付元数据记载为 Python 有向 Dijkstra（NetworkX）。源码归档包含 <code>rebuild_matrix_v20261202.py</code>。</dd></div>
                <div><dt>道路接入</dt><dd>人口需求点与机构按弧段垂足接入机动车路网。该版矩阵为路网净距离，两端接入段单列。</dd></div>
                <div><dt>道路范围</dt><dd>模型使用交付范围内的道路。裁剪可能切断经研究区外绕行的路线，尤其是边缘位置和单向道路。</dd></div>
                <div><dt>核验与验收</dt><dd>MapGIS 抽样路径用于交叉核验。正式模式按交付包内验收元信息、距离矩阵核验材料和系统校验结果启用。</dd></div>
                <div v-if="currentAnalysisSource"><dt>当前空间成果</dt><dd>{{ currentAnalysisSource.label }} · {{ currentAnalysisSource.version }}</dd></div>
                <div v-if="currentAnalysisSource?.scenario_scope"><dt>试算范围</dt><dd>纳入 {{ currentAnalysisSource.scenario_scope.included_facility_count }} 家机构，{{ currentAnalysisSource.scenario_scope.excluded_facility_count }} 家待核验机构未纳入。</dd></div>
              </dl>
              <details v-if="currentAnalysisSource?.scenario_scope" class="source-excerpt">
                <summary>查看当前成果原始溯源资料</summary>
                <pre>{{ [currentAnalysisSource.scenario_scope.method, ...currentAnalysisSource.scenario_scope.limitations].filter(Boolean).join('\n\n') }}</pre>
              </details>
            </details>
          </template>
          <p v-else>合成夹具与抽象地图仅用于验证计算和界面。</p>
        </div>
      </dialog>
    </div>
  </div>
</template>

<style scoped>
/* ---- 页面外壳 ---- */
.app-frame { display: flex; min-height: 100vh; background: var(--bg); }
.app-main { flex: 1; min-width: 0; margin-left: 208px; display: flex; flex-direction: column; min-height: 100vh; }
.page-content { flex: 1; min-height: 0; display: flex; flex-direction: column; overflow-y: auto; }

/* ---- 综合分析切换 ---- */
.spatial-navigation { display: grid; gap: 10px; padding: 14px 18px 0; }
.analysis-nav-grid { display: flex; gap: 4px; padding: 5px; border: 1px solid var(--card-border); border-radius: 14px; background: var(--card); box-shadow: var(--shadow-sm); }
.analysis-nav-grid button { flex: 1; min-height: 44px; border: 0; border-radius: 10px; color: var(--text); background: transparent; font-size: 14px; font-weight: 650; }
.analysis-nav-grid button.active { color: var(--on-accent); background: var(--primary); }
/* ---- 中间面板卡片 ---- */
.panel-card { padding: 14px 16px; border: 1px solid var(--card-border); border-radius: var(--radius-lg); background: var(--card); box-shadow: var(--shadow-sm); }
.panel-card .section-heading { margin-bottom: 14px; }
.panel-card-controls { padding: 0; }
.panel-card-controls :deep(.scenario-controls) { padding: 16px 18px; }
.spatial-dashboard {
  grid-template-columns: 274px minmax(0, 1fr) 224px;
  grid-template-rows: minmax(0, 1fr);
  grid-template-areas: 'controls map inspector';
  align-items: stretch;
  flex: none;
  height: calc(100svh - 126px);
  min-height: 560px;
  padding: 12px 20px 16px;
}
.spatial-dashboard > .dashboard-middle { grid-area: controls; display: flex; padding: 0; overflow: auto; }
.spatial-dashboard .facility-panel { display: flex; flex: 1 1 0; min-height: 230px; flex-direction: column; }
.spatial-dashboard .panel-card-controls { flex: none; }
.spatial-dashboard .dashboard-map { grid-area: map; height: 100%; min-height: 0; }
.dashboard-inspector { grid-area: inspector; align-self: start; min-width: 0; overflow: auto; max-height: 100%; }
.facility-panel .facility-list { flex: 1; min-height: 0; max-height: none; }
.facility-marker[data-state="open"] { background: #1d5f9f; }
.facility-marker[data-state="closed"] { background: #8493a5; }
.facility-marker[data-state="unknown"] { background: #b98235; }
.result-wait { color: var(--text-muted); margin: 8px 0; font-size: 13px; }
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
.panel-card .primary-metric { background: var(--card); }
.panel-card .metric-grid .metric-card:nth-child(1) { background: var(--card); }
.panel-card .metric-grid .metric-card:nth-child(2) { background: var(--card); }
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

.spatial-full { flex: 1; min-height: 0; display: flex; padding: 12px 20px; }

@media (max-width: 1100px) {
  .app-frame { flex-direction: column; }
  .app-main { margin-left: 0; }
  .spatial-dashboard { grid-template-columns: 246px minmax(0, 1fr) 180px; }
}
@media (max-width: 850px) {
  .spatial-dashboard { grid-template-columns: minmax(0, 1fr); grid-template-rows: auto; grid-template-areas: 'controls' 'map' 'inspector'; height: auto; }
  .spatial-dashboard .dashboard-map { min-height: 500px; }
  .facility-panel .facility-list { max-height: 180px; }
}
.data-dialog { width: min(650px, 90vw); max-height: 85vh; padding: 0; border: 1px solid var(--divider); border-radius: 12px; color: var(--text); background: var(--card); }
.data-dialog::backdrop { background: rgb(27 39 31 / 48%); }
.data-dialog header { position: sticky; top: 0; display: flex; justify-content: space-between; align-items: center; padding: 16px 20px; border-bottom: 1px solid var(--divider); background: var(--card); }
.data-dialog h2 { margin: 0; font-size: 20px; }
.data-dialog-body { padding: 4px 20px 18px; font-size: 14px; line-height: 1.65; }
.data-dialog dl { margin: 0; }
.data-dialog dl div { display: grid; grid-template-columns: 10em 1fr; gap: 8px; padding: 7px 0; border-bottom: 1px solid var(--divider); }
.data-dialog dd { margin: 0; overflow-wrap: anywhere; }
.coverage-totals { margin: 8px 0 0; font-size: 13px; }.coverage-totals div { display: flex; justify-content: space-between; gap: 6px; padding: 7px 0; border-bottom: 1px solid var(--divider); }.coverage-totals dd { margin: 0; font-weight: 650; white-space: nowrap; font-variant-numeric: tabular-nums; }.coverage-totals dt { white-space: nowrap; }
.technical-provenance { margin-top: 14px; padding: 8px 10px; border: 1px solid var(--divider); border-radius: 8px; }
.technical-provenance summary { cursor: pointer; font-weight: 650; }
.source-excerpt { margin: 8px 0 0; }
.source-excerpt pre { white-space: pre-wrap; overflow-wrap: anywhere; max-height: 280px; overflow: auto; padding: 10px; background: var(--surface-soft); font: inherit; }
</style>
