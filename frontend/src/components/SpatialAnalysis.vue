<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import type { DataMode } from '../types/api'
import type { ReferenceStatus } from '../api/reference'
import { geometryPath, matchesMode, projection, spatialApi, statusColors, statusNames } from '../api/spatialAnalysis'
import type { AnalysisView, SpatialResult } from '../api/spatialAnalysis'
import AnalysisMaps from './AnalysisMaps.vue'
import ScenarioCharts from './charts/ScenarioCharts.vue'

const props = withDefaults(defineProps<{ mode: DataMode; view: AnalysisView; active?: boolean; dataVersion?: string | null; reference?: ReferenceStatus | null }>(), { active: true })
const emit = defineEmits<{ requestDemo: []; realLoaded: [] }>()
const data = ref<SpatialResult | null>(null)
const busy = ref(false)
const error = ref('')
const download = ref('')
const selectedId = ref('')
const search = ref('')
const importOpen = ref(false)
const fileInputs = ref<Record<string, File>>({})
let generation = 0
watch(() => [props.mode, props.dataVersion], () => {
  generation++
  data.value = null; error.value = ''; download.value = ''; selectedId.value = ''; fileInputs.value = {}; importOpen.value = false
  busy.value = false
  if (props.mode === 'real_validated' && props.active !== false) loadReal()
}, { immediate: true })
watch(() => props.active, active => {
  if (active && props.mode === 'real_validated' && !data.value) loadReal()
})
watch(() => props.view, () => { search.value = '' })
const heading = computed(() => ({ daynight: '昼夜可达性对比', gaps: '夜间服务缺口', optimization: '优化前后对比' })[props.view])
const fmt = (value: number | null | undefined) => value == null ? '—' : new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 2 }).format(value)
const name = (value: string) => statusNames[value] ?? value
const selected = computed(() => data.value?.grids.find(g => g.properties.grid_id === selectedId.value)?.properties)
const filtered = computed(() => data.value?.grids.filter(g => `${g.properties.grid_id} ${g.properties.region_id ?? ''}`.toLowerCase().includes(search.value.trim().toLowerCase())) ?? [])
const regions = computed(() => data.value?.regions.filter(r => `${r.region_id} ${r.grid_ids}`.toLowerCase().includes(search.value.trim().toLowerCase())) ?? [])
const panels = computed(() => props.view === 'daynight'
  ? [{ title: '14:00 日间', column: 'day_status' as const }, { title: '21:00 夜间', column: 'night_status' as const }]
  : props.view === 'gaps' ? [{ title: '21:00 夜间缺口', column: 'night_status' as const }]
    : [{ title: 'K = 0 夜间基线', column: 'night_status' as const }, { title: `K = ${data.value?.k ?? '—'} 优化后`, column: 'optimization_class' as const }])
const project = computed(() => data.value ? projection(data.value) : () => [0, 0] as [number, number])
const legend = computed(() => props.view === 'optimization' ? ['baseline', 'gained', 'still_uncovered', 'unknown'] : ['covered', 'uncovered', 'unknown'])
const metrics = computed(() => {
  const result = data.value
  if (!result) return []
  const day = result.coverage['14:00'], night = result.coverage['21:00']
  if (props.view === 'daynight') return [['日间覆盖人口', day.covered_population], ['夜间覆盖人口', night.covered_population], ['夜间未覆盖人口', night.uncovered_population], ['夜间未知人口', night.unknown_population ?? 0]] as const
  if (props.view === 'gaps') return [[result.mode === 'review' ? '情景缺口人口' : '确认缺口人口', result.region_summary.uncovered_population], [result.mode === 'review' ? '情景内未知人口' : '未知人口', result.region_summary.unknown_population], ['缺口区域数', result.regions.length], ['缺口网格数', result.regions.reduce((sum, r) => sum + r.grid_count, 0)]] as const
  const o = result.optimization
  // Sum explicit states; unknown population must never become confirmed uncovered.
  const remaining = o ? result.grids.filter(g => g.properties.optimization_class === 'still_uncovered').reduce((sum, g) => sum + g.properties.pop_0_14, 0) : null
  return [['原有覆盖人口', o?.baseline_population], ['优化后覆盖人口', o?.optimized_population], ['新增覆盖人口', o?.newly_covered_population], ['仍未覆盖人口', remaining]] as const
})

async function update(operation: () => Promise<SpatialResult>) {
  if (busy.value) return
  const current = generation, mode = props.mode
  busy.value = true; error.value = ''; download.value = ''
  try {
    const result = await operation()
    if (current !== generation) return
    if (!matchesMode(result, mode)) throw new Error('成果模式与当前数据模式不一致，请选择对应模式和经过验收的成果。')
    if (mode === 'real_validated' && props.dataVersion && result.version !== props.dataVersion) throw new Error('分析成果与当前数据版本不一致。')
    data.value = result; selectedId.value = ''; importOpen.value = false
    if (result.label === 'REAL_SOURCE_SCENARIO') emit('realLoaded')
  } catch (e) { if (current === generation) error.value = e instanceof Error ? e.message : '操作未完成' }
  finally { if (current === generation) busy.value = false }
}
function loadDemo() { if (props.mode === 'synthetic_demo') void update(() => spatialApi.demo()) }
function loadReal() { if (props.mode === 'real_validated') void update(() => spatialApi.real()) }
async function requestDemo() {
  emit('requestDemo')
  await nextTick()
  loadDemo()
}
function selectScenario(event: Event, field: 'threshold' | 'k' | 'adjacency') {
  const result = data.value
  if (!result) return
  const input = event.target as HTMLSelectElement, value = input.value
  let threshold = result.threshold_m, k = result.k, adjacency = result.adjacency
  if (field === 'threshold') {
    threshold = Number(value)
    if (k !== null && !result.options.find(o => o.threshold_m === threshold)?.k_values.includes(k)) k = null
  } else if (field === 'k') k = value === 'none' ? null : Number(value)
  else adjacency = value as 'rook' | 'queen'
  // Failed requests leave both the displayed result and controls at the last valid values.
  input.value = String(field === 'threshold' ? result.threshold_m : field === 'k' ? result.k ?? 'none' : result.adjacency)
  void update(() => spatialApi.select(result, threshold, k, adjacency))
}
function selectChartK(k: number) {
  const result = data.value
  if (!result || result.k === k) return
  void update(() => spatialApi.select(result, result.threshold_m, k, result.adjacency))
}
function pickFile(event: Event, field: string) {
  const file = (event.target as HTMLInputElement).files?.[0]
  if (file) fileInputs.value[field] = file
  else delete fileInputs.value[field]
}
async function importFiles() {
  await update(async () => {
    const files = fileInputs.value
    if (Object.values(files).reduce((sum, f) => sum + f.size, 0) > 16 * 1024 * 1024) throw new Error('所选文件总计不能超过16MB。')
    const bundle: Record<string, any> = {}
    for (const key of ['config', 'comparison', 'metadata', 'grid']) {
      if (!files[key]) throw new Error('请选择配置、模型结果、元数据和人口网格四类文件。')
      bundle[key] = JSON.parse((await files[key].text()).replace(/^\uFEFF/, ''))
    }
    const output = bundle.config.output_kind
    if ((props.mode === 'synthetic_demo' && output !== 'synthetic') || (props.mode === 'real_validated' && output !== 'formal' && !(output === 'review' && bundle.metadata.data_label === 'REAL_SOURCE_SCENARIO' && bundle.metadata.scenario_scope))) throw new Error('配置模式不匹配：真实数据需提供formal成果或注明范围的真实数据试算，合成演示仅接受synthetic。')
    if (bundle.config.facilities) {
      if (!files.facilities) throw new Error('此配置需要医院点文件。')
      bundle.facilities = JSON.parse((await files.facilities.text()).replace(/^\uFEFF/, ''))
    }
    return spatialApi.import(bundle)
  })
}
async function exportResults() {
  if (!data.value || busy.value) return
  const current = generation
  busy.value = true; error.value = ''; download.value = ''
  try {
    const result = await spatialApi.export(data.value)
    if (current !== generation) return
    if (!/^\/download\/[a-f0-9]+$/.test(result.download_url)) throw new Error('导出地址不正确。')
    download.value = '/spatial-analysis' + result.download_url
  } catch (e) { if (current === generation) error.value = e instanceof Error ? e.message : '导出未完成' }
  finally { if (current === generation) busy.value = false }
}
</script>

<template>
  <section class="integrated-analysis" :aria-label="heading" :aria-busy="busy">
    <section class="map-column spatial-main">
      <div class="map-toolbar">
        <div class="map-heading"><span class="map-heading-icon">⌖</span><div><strong>{{ heading }}</strong><small>模型成果关联 · 同范围、同尺度</small></div></div>
        <button class="button-secondary small-action" :disabled="busy" @click="importOpen = !importOpen">导入成果</button>
      </div>
      <div class="spatial-surface">
        <div v-if="error" class="message-box error-box" role="alert">{{ error }}</div>
        <form v-if="importOpen" class="spatial-import" @submit.prevent="importFiles">
          <strong>导入同版本分析成果</strong>
          <p>选择模型导出结果及匹配的网格。已验收成果与注明范围的真实数据试算分别标识。</p>
          <label v-for="field in [['config','配置 JSON'],['comparison','模型对比结果 JSON'],['metadata','数据元信息 JSON'],['grid','人口网格 GeoJSON'],['facilities','医院点 GeoJSON（按配置）']]" :key="field[0]">
            {{ field[1] }}<input type="file" accept=".json,.geojson,application/json" :disabled="busy" @change="pickFile($event, field[0]!)" />
          </label>
          <button class="button-primary" :disabled="busy" type="submit">校验并载入</button>
        </form>
        <template v-if="data">
          <div v-if="data.mode === 'synthetic'" class="result-synthetic-label">SYNTHETIC_TEST_ONLY · 合成网格，不对应武汉实际位置</div>
          <div v-else-if="data.scenario_scope" class="source-scenario-label">
            <strong>真实数据试算</strong>
            <span>源道路网络 · {{ data.scenario_scope.included_facility_count }}家时段明确机构 · {{ data.grids.length }}个人口网格</span>
            <small>
              <template v-if="data.scenario_scope.excluded_facility_count">另有 {{ data.scenario_scope.excluded_facility_count }} 家机构因时段待核验未纳入。</template>
              按路网净距离计算，不含两端接入段。结果待验收。
            </small>
          </div>
          <div class="spatial-controls">
            <label>距离阈值<select aria-label="综合分析距离阈值" :value="data.threshold_m" :disabled="busy" @change="selectScenario($event, 'threshold')"><option v-for="option in data.options" :key="option.threshold_m" :value="option.threshold_m">{{ option.threshold_m / 1000 }} km</option></select></label>
            <label v-if="view === 'optimization'">优化情景<select aria-label="综合分析K值" :value="data.k ?? 'none'" :disabled="busy" @change="selectScenario($event, 'k')"><option value="none">仅覆盖结果</option><option v-for="value in data.options.find(o => o.threshold_m === data!.threshold_m)?.k_values ?? []" :key="value" :value="value">K = {{ value }}</option></select></label>
            <label v-if="view === 'gaps'">相邻规则<select aria-label="缺口相邻规则" :value="data.adjacency" :disabled="busy" @change="selectScenario($event, 'adjacency')"><option value="rook">共边</option><option value="queen">共边或共点</option></select></label>
            <span>{{ data.grids.length }} 个网格</span>
          </div>
          <AnalysisMaps v-if="data.mode !== 'synthetic'" :data="data" :view="view" :selected-id="selectedId"
            :reference="reference" @select="selectedId = $event" />
          <div v-else class="spatial-maps" :class="{ single: view === 'gaps' }">
            <figure v-for="panel in panels" :key="panel.column">
              <figcaption>{{ panel.title }}</figcaption>
              <div v-if="panel.column === 'optimization_class' && !data.optimization" class="results-empty"><strong>此情景未载入优化结果</strong><p>选择已导出的K值，或导入包含优化结果的成果。</p></div>
              <svg v-else viewBox="0 0 400 320" role="group" :aria-label="panel.title + '对比地图'">
                <path v-for="grid in data.grids" :key="grid.properties.grid_id" :d="geometryPath(grid.geometry, project)" :fill="statusColors[grid.properties[panel.column]] ?? statusColors.unknown" fill-rule="evenodd" class="spatial-grid" :class="{ selected: grid.properties.grid_id === selectedId }" tabindex="0" role="button" :aria-label="`${grid.properties.grid_id} ${name(grid.properties[panel.column])} ${fmt(grid.properties.pop_0_14)}人`" @click="selectedId = grid.properties.grid_id" @keydown.enter="selectedId = grid.properties.grid_id" @keydown.space.prevent="selectedId = grid.properties.grid_id"><title>{{ grid.properties.grid_id }} · {{ name(grid.properties[panel.column]) }}</title></path>
                <template v-if="view === 'gaps'"><path v-for="(geometry, id) in data.region_geometries" :key="id" :d="geometryPath(geometry, project)" class="spatial-region" /></template>
                <template v-if="panel.column === 'optimization_class'"><g v-for="facility in data.selected_facilities" :key="facility.id" :transform="`translate(${project(facility.coordinates).join(',')})`"><circle r="7" fill="#1d5f9f" stroke="white" stroke-width="2" /><text x="10" y="-7">{{ facility.id }}</text></g></template>
                <text x="370" y="24">N ↑</text>
              </svg>
            </figure>
          </div>
          <div class="spatial-legend"><span v-for="key in legend" :key="key"><i :style="{ background: statusColors[key] }"></i>{{ name(key) }}</span><span v-if="view === 'gaps'">虚线：相邻缺口区域</span></div>
          <p class="spatial-selection" aria-live="polite">{{ selected ? `${selected.grid_id} · ${fmt(selected.pop_0_14)} 人 · 日间${name(selected.day_status)} · 夜间${name(selected.night_status)}${selected.region_id ? ' · ' + selected.region_id : ''}` : '点击网格查看人口与覆盖状态。' }}</p>
          <ScenarioCharts :data="data" :view="view" :busy="busy" :selected-id="selectedId"
            @select-k="selectChartK" @select-grid="selectedId = $event" />
          <div class="spatial-table-heading"><strong>{{ view === 'gaps' ? '缺口区域排名' : '网格结果明细' }}</strong><input v-model="search" aria-label="搜索网格或缺口区域" placeholder="搜索网格 / 区域编号" /></div>
          <div class="spatial-table-wrap"><table>
            <thead><tr v-if="view === 'gaps'"><th>区域</th><th>人口</th><th>缺口占比</th><th>网格数</th></tr><tr v-else><th>网格</th><th>人口</th><th>{{ view === 'daynight' ? '日间' : '基线' }}</th><th>{{ view === 'daynight' ? '夜间' : '优化后' }}</th></tr></thead>
            <tbody v-if="view === 'gaps'"><tr v-for="region in regions" :key="region.region_id"><td><button @click="selectedId = region.grid_ids.split(';')[0]!">{{ region.rank }}. {{ region.region_id }}</button></td><td>{{ fmt(region.uncovered_population) }}</td><td>{{ region.share_of_gap_pct === null ? '—' : fmt(region.share_of_gap_pct) + '%' }}</td><td>{{ region.grid_count }}</td></tr><tr v-if="!regions.length"><td colspan="4">{{ search ? '没有匹配记录' : '没有确认的缺口区域；未知结果仍需核查。' }}</td></tr></tbody>
            <tbody v-else><tr v-for="grid in filtered" :key="grid.properties.grid_id"><td><button @click="selectedId = grid.properties.grid_id">{{ grid.properties.grid_id }}</button></td><td>{{ fmt(grid.properties.pop_0_14) }}</td><td>{{ name(view === 'daynight' ? grid.properties.day_status : grid.properties.night_status) }}</td><td>{{ name(view === 'daynight' ? grid.properties.night_status : grid.properties.optimization_class) }}</td></tr><tr v-if="!filtered.length"><td colspan="4">没有匹配记录</td></tr></tbody>
          </table></div>
        </template>
        <div v-else class="results-empty spatial-empty"><span class="results-empty-icon">▤</span><strong>{{ mode === 'real_validated' ? '正在连接真实分析成果' : '尚未载入合成演示' }}</strong><p>载入同版本模型结果、人口网格与元数据后，查看昼夜对比、缺口分布和优化前后变化。</p><button v-if="mode === 'synthetic_demo'" class="button-primary" :disabled="busy" @click="loadDemo">载入合成演示</button><template v-else><button class="button-primary" :disabled="busy" @click="loadReal">载入真实数据试算</button><button class="button-secondary" :disabled="busy" @click="requestDemo">查看本功能的合成演示</button></template></div>
        <p v-if="busy" class="result-note" role="status">正在校验与处理，请稍候…</p>
      </div>
    </section>
    <aside class="right-rail spatial-summary">
      <section class="results-panel"><div class="section-heading"><div><p class="eyebrow">综合分析</p><h2>{{ heading }}</h2></div><span v-if="data?.mode === 'synthetic'" class="result-demo-mark">TEST ONLY</span></div>
        <template v-if="data">
          <div class="metric-card primary-metric"><span>{{ metrics[0]?.[0] }}</span><strong>{{ fmt(metrics[0]?.[1]) }}<small>人</small></strong></div>
          <div class="metric-grid"><div v-for="metric in metrics.slice(1)" :key="metric[0]" class="metric-card"><span>{{ metric[0] }}</span><strong>{{ fmt(metric[1]) }}</strong></div></div>
          <div v-if="view === 'daynight'" class="candidate-section"><div class="subsection-title"><strong>昼夜人口变化</strong></div><div v-for="transition in data.transitions" :key="transition.change" class="data-source-row"><span>{{ name(transition.change) }}</span><b>{{ fmt(transition.population) }} 人</b></div></div>
          <div v-if="view === 'optimization'" class="candidate-section"><div class="subsection-title"><strong>模型推荐机构</strong></div><div class="no-candidates">{{ data.optimization ? (data.selected_facilities.map(f => f.name ? `${f.name}（${f.id}）` : f.id).join('、') || '无新增机构') : '待载入优化结果' }}</div></div>
          <div class="data-status-panel"><div class="status-panel-title"><strong>当前成果来源</strong></div><p>{{ data.scenario_scope ? '真实来源数据 · 原项目覆盖/MCLP模型' : data.label }}<br />版本：{{ data.version }}<br />阈值：{{ data.threshold_m }} m</p><p>{{ data.mode === 'synthetic' ? '抽象合成测试，不作为武汉研究结论。' : data.mode === 'review' ? '真实数据情景试算，未标记为正式验收成果。' : '使用已验收模型成果；空间统计与来源版本一致。' }}</p><details v-if="data.scenario_scope" class="scenario-scope"><summary>计算范围与假设</summary><p>{{ data.scenario_scope.method }}</p><p v-for="item in data.scenario_scope.limitations" :key="item">{{ item }}</p><p>{{ data.scenario_scope.large_access_gap_count }}个源点距最近道路超过100米，接入位置待核验。</p></details></div>
          <button class="button-primary export-analysis" :disabled="busy" @click="exportResults">生成专题图与结果包</button>
          <a v-if="download" :href="download" class="button-secondary download-analysis" download>下载分析结果 ZIP</a>
        </template>
        <div v-else class="results-empty"><strong>结果待载入</strong><p>人口、缺口与优化统计将在成果校验通过后显示。</p></div>
        <p class="result-note">{{ view === 'gaps' ? '按确认未覆盖网格的邻接关系分组；未知结果单独统计。区域排名不代表统计显著性热点。' : view === 'optimization' ? '展示已有MCLP输出。切换K值仅选择已导出的情景；未重新求解模型。' : '按网格编号关联14:00与21:00结果；两幅地图保持同范围、同尺度。' }}</p>
      </section>
    </aside>
  </section>
</template>

<style scoped>
.source-scenario-label { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; padding: 9px 11px; margin-bottom: 12px; border-left: 3px solid #337ca7; background: var(--primary-soft); color: var(--on-accent); font-size: 10px; line-height: 1.6; }.source-scenario-label small { width: 100%; color: var(--text-muted); }.scenario-scope summary { cursor: pointer; color: var(--on-accent); font-size: 10px; }.scenario-scope p { line-height: 1.7; }
.integrated-analysis { grid-column: 2 / -1; display: grid; grid-template-columns: minmax(360px,1fr) 314px; min-width: 0; }
.spatial-main { min-height: 600px; }.small-action { height: 28px; padding: 0 10px; }
.spatial-surface { flex: 1; padding: 13px; border: 1px solid var(--divider); border-radius: 0 0 9px 9px; background: #fff; min-width: 0; }
.spatial-controls { display: flex; flex-wrap: wrap; align-items: end; gap: 10px; margin-bottom: 12px; font-size: 10px; color: var(--text-muted); }
.spatial-controls label { display: flex; flex-direction: column; gap: 5px; }.spatial-controls select { height: 30px; padding: 0 8px; border: 1px solid var(--line); border-radius: 5px; color: var(--heading); background: #fff; }.spatial-controls > span { margin-left: auto; padding-bottom: 7px; }
.spatial-maps { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }.spatial-maps.single { grid-template-columns: 1fr; }
figure { margin: 0; min-width: 0; border: 1px solid #dce4eb; border-radius: 6px; background: var(--surface-soft); overflow: hidden; }figcaption { padding: 9px 10px; border-bottom: 1px solid #dfe7ef; color: var(--heading); font-size: 11px; font-weight: 600; }
svg { display: block; width: 100%; min-height: 210px; max-height: 360px; }svg text { fill: #355a7c; font-size: 10px; }.spatial-grid { stroke: #fff; stroke-width: 1.5; cursor: pointer; }.spatial-grid.selected, .spatial-grid:focus { stroke: #0d2343; stroke-width: 4; outline: none; }.spatial-region { fill: none; stroke: #753c48; stroke-width: 2; stroke-dasharray: 5 3; pointer-events: none; }
.spatial-legend { display: flex; flex-wrap: wrap; gap: 8px 12px; padding: 12px 0 5px; font-size: 9px; color: var(--text-muted); }.spatial-legend span { display: flex; align-items: center; gap: 5px; }.spatial-legend i { width: 8px; height: 8px; border-radius: 2px; }.spatial-selection { min-height: 30px; margin: 5px 0; color: var(--text); font-size: 10px; line-height: 1.7; }
.spatial-table-heading { display: flex; flex-wrap: wrap; align-items: center; gap: 9px; margin: 10px 0; color: var(--heading); font-size: 11px; }.spatial-table-heading input { margin-left: auto; width: 155px; min-width: 0; padding: 7px; border: 1px solid var(--line); border-radius: 5px; font-size: 10px; }.spatial-table-wrap { max-height: 220px; overflow: auto; border: 1px solid #e5eaf0; border-radius: 6px; }table { width: 100%; border-collapse: collapse; font-size: 10px; text-align: left; }th, td { padding: 9px; border-bottom: 1px solid var(--divider); color: var(--text); }th { position: sticky; top: 0; background: var(--surface-soft); font-weight: 600; }td button { border: 0; padding: 0; background: none; color: #24629c; text-align: left; }
.spatial-empty { min-height: 390px; }.spatial-empty p { max-width: 350px; font-size: 11px; }.spatial-empty button { margin-top: 18px; padding: 0 20px; }.spatial-import { padding: 12px; margin-bottom: 12px; border: 1px solid #dce8f3; border-radius: 7px; background: #f7fafc; font-size: 11px; color: var(--text); }.spatial-import label { display: grid; grid-template-columns: 160px minmax(0,1fr); gap: 8px; margin: 9px 0; }.spatial-import input { width: 100%; font-size: 10px; }.spatial-import button { padding: 0 15px; }
.spatial-summary { display: block; }.export-analysis, .download-analysis { width: 100%; margin-top: 12px; text-decoration: none; }.message-box { margin: 0 0 10px; }
@media(min-width:1600px) { .integrated-analysis { grid-template-columns: minmax(500px,1fr) 350px; } }
@media(max-width:1200px) { .integrated-analysis { grid-template-columns: minmax(330px,1fr) 280px; } }
@media(max-width:980px) { .integrated-analysis { grid-template-columns: minmax(0,1fr); grid-row: 1 / span 2; }.spatial-summary { grid-column: 1; }.spatial-maps { grid-template-columns: 1fr; }.spatial-main { min-height: 550px; } }
@media(max-width:650px) { .integrated-analysis { display: block; }.spatial-import label { grid-template-columns: 1fr; } }
</style>
