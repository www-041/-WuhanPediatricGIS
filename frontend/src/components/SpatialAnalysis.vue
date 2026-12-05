<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import type { DataMode } from '../types/api'
import type { ReferenceStatus } from '../api/reference'
import { geometryPath, matchesMode, projection, spatialApi, statusColors, statusNames } from '../api/spatialAnalysis'
import type { AnalysisView, SpatialResult } from '../api/spatialAnalysis'
import AnalysisMaps from './AnalysisMaps.vue'
import ScenarioCharts from './charts/ScenarioCharts.vue'
import { dayNightResult, gapInterpretation, optimizationInterpretation, optimizationRows, populationText, rankedGaps, rateText } from './analysisInsights'

const props = withDefaults(defineProps<{ mode: DataMode; view: AnalysisView; active?: boolean; dataVersion?: string | null; reference?: ReferenceStatus | null }>(), { active: true })
const emit = defineEmits<{ requestDemo: []; realLoaded: []; openOptimization: []; sourceChanged: [source: Pick<SpatialResult, 'version' | 'label' | 'scenario_scope'> | null] }>()
const data = ref<SpatialResult | null>(null)
const busy = ref(false)
const error = ref('')
const download = ref('')
const selectedId = ref('')
const mapRegion = ref<HTMLElement | null>(null)
const focus = ref<{ kind: 'grid' | 'region' | 'facility'; id: string } | null>(null)
const search = ref('')
const importOpen = ref(false)
const fileInputs = ref<Record<string, File>>({})
let generation = 0
watch(() => [props.mode, props.dataVersion], () => {
  generation++
  data.value = null; emit('sourceChanged', null); error.value = ''; download.value = ''; selectedId.value = ''; fileInputs.value = {}; importOpen.value = false
  busy.value = false
  if (props.mode === 'real_validated' && props.active !== false) loadReal()
}, { immediate: true })
watch(() => props.active, active => {
  if (active && props.mode === 'real_validated' && !data.value) loadReal()
})
watch(() => props.view, () => { search.value = ''; focus.value = null; selectedId.value = '' })
const heading = computed(() => ({ daynight: '昼夜可达性对比', gaps: '夜间服务缺口', optimization: '优化前后对比' })[props.view])
const fmt = (value: number | null | undefined) => value == null ? '—' : new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 2 }).format(value)
const name = (value: string) => statusNames[value] ?? value
const selected = computed(() => data.value?.grids.find(g => g.properties.grid_id === selectedId.value)?.properties)
const filtered = computed(() => data.value?.grids.filter(g => g.properties.grid_id.toLowerCase().includes(search.value.trim().toLowerCase())) ?? [])
const regions = computed(() => data.value ? rankedGaps(data.value.regions).filter(r => `${r.region_id} ${r.grid_ids}`.toLowerCase().includes(search.value.trim().toLowerCase())) : [])
const panels = computed(() => props.view === 'daynight'
  ? [{ title: '14:00 日间', column: 'day_status' as const }, { title: '21:00 夜间', column: 'night_status' as const }]
  : props.view === 'gaps' ? [{ title: '21:00 夜间缺口', column: 'night_status' as const }]
    : [{ title: 'K = 0 夜间基线', column: 'night_status' as const }, { title: `K = ${data.value?.k ?? '—'} 优化后`, column: 'optimization_class' as const }])
const project = computed(() => data.value ? projection(data.value) : () => [0, 0] as [number, number])
const legend = computed(() => props.view === 'optimization' ? ['baseline', 'gained', 'still_uncovered', 'unknown'] : ['covered', 'uncovered', 'unknown'])
const rate = (covered: number | undefined, total: number) => covered == null || total <= 0 ? null : covered / total * 100
const pct = (value: number | null) => value == null ? '—' : value.toFixed(2) + '%'
const summaryNumber = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 1 })
const metric = (label: string, value: number | null | undefined, unit = '人') => ({
  label, value: value == null ? '—' : summaryNumber.format(value), unit,
})
const metrics = computed(() => {
  const result = data.value
  if (!result) return []
  const day = result.coverage['14:00'], night = result.coverage['21:00']
  if (props.view === 'daynight') return [
    { label: '日间覆盖率', value: pct(rate(day.covered_population, day.total_population)) },
    { label: '夜间覆盖率', value: pct(rate(night.covered_population, night.total_population)) },
    metric('夜间减少覆盖人口', result.transitions.find(row => row.change === 'night_lost')?.population),
    metric('夜间未覆盖人口', night.uncovered_population),
  ]
  if (props.view === 'gaps') return [
    metric('夜间未覆盖人口', result.region_summary.uncovered_population),
    metric('缺口网格数', result.regions.reduce((sum, region) => sum + region.grid_count, 0), '个'),
    metric('缺口区域数', result.regions.length, '个'),
    ...(result.region_summary.unknown_population ? [metric('未知人口', result.region_summary.unknown_population)] : []),
  ]
  const o = result.optimization
  const before = rate(o?.baseline_population ?? night.covered_population, night.total_population)
  const after = rate(o?.optimized_population, night.total_population)
  const remaining = o ? result.grids.filter(g => g.properties.optimization_class === 'still_uncovered').reduce((sum, g) => sum + g.properties.pop_0_14, 0) : null
  return [
    { label: '现状覆盖率', value: pct(before) },
    { label: '优化覆盖率', value: pct(after), unit: before != null && after != null ? '+' + (after - before).toFixed(2) + ' 个百分点' : undefined },
    metric('新增覆盖人口', o?.newly_covered_population),
    metric('仍未覆盖人口', remaining),
  ]
})
const sourceStatus = computed(() => data.value?.mode === 'review' ? '真实数据试算'
  : data.value?.mode === 'formal' ? '已验收分析成果' : 'SYNTHETIC_TEST_ONLY')
const dayNight = computed(() => data.value && dayNightResult(data.value))
const commentary = computed(() => {
  const result = data.value
  if (!result) return ''
  if (props.view === 'daynight') return dayNight.value?.interpretation ?? ''
  if (props.view === 'gaps') return gapInterpretation(result)
  return optimizationInterpretation(result, optimizationRows(result.optimization_trend ?? []))
})
const detailMetrics = computed(() => {
  if (props.view !== 'daynight' || !dayNight.value) return metrics.value.slice(0, 3).concat(
    props.view === 'gaps' ? metrics.value.slice(3) : [],
  )
  const { difference, dayRate, nightRate } = dayNight.value
  return [
    { label: '日间覆盖率', value: rateText(dayRate) },
    { label: '夜间覆盖率', value: rateText(nightRate) },
    { label: difference != null && difference < 0 ? '夜间上升' : '夜间下降', value: difference == null ? '—' : Math.abs(difference).toFixed(2), unit: difference == null ? undefined : '个百分点' },
  ]
})
const transitionDetails = computed(() => ['both_covered', 'night_lost', 'night_gained', 'both_uncovered', 'unknown'].map(key => ({
  key, label: key === 'unknown' ? '覆盖关系未知' : name(key), population: data.value?.transitions.find(row => row.change === key)?.population,
})))
function locateGrid(id: string) {
  selectedId.value = id
  focus.value = { kind: 'grid', id }
}
function locateRegion(region: SpatialResult['regions'][number]) {
  selectedId.value = region.grid_ids.split(';')[0] ?? ''
  focus.value = { kind: 'region', id: region.region_id }
  mapRegion.value?.scrollIntoView?.({ block: 'nearest' })
}

async function update(operation: () => Promise<SpatialResult>) {
  if (busy.value) return
  const current = generation, mode = props.mode
  busy.value = true; error.value = ''; download.value = ''
  try {
    const result = await operation()
    if (current !== generation) return
    if (!matchesMode(result, mode)) throw new Error('成果模式与当前数据模式不一致，请选择对应模式和经过验收的成果。')
    if (mode === 'real_validated' && props.dataVersion && result.version !== props.dataVersion) throw new Error('分析成果与当前数据版本不一致。')
    data.value = result; selectedId.value = ''; focus.value = null; importOpen.value = false
    emit('sourceChanged', { version: result.version, label: result.label, scenario_scope: result.scenario_scope })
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
function selectAdjacency(event: Event) {
  const result = data.value
  if (!result) return
  const input = event.target as HTMLSelectElement, value = input.value
  input.value = result.adjacency
  void update(() => spatialApi.select(result, result.threshold_m, result.k, value as 'rook' | 'queen'))
}
function selectChartK(k: number | null) {
  const result = data.value
  if (!result || result.k === k) return
  void update(() => spatialApi.select(result, result.threshold_m, k, result.adjacency))
}
function selectThreshold(threshold: number) {
  const result = data.value
  if (!result || result.threshold_m === threshold) return
  const allowed = result.options.find(option => option.threshold_m === threshold)?.k_values
  const k = result.k != null && allowed?.includes(result.k) ? result.k : null
  void update(() => spatialApi.select(result, threshold, k, result.adjacency))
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
    <header class="analysis-toolbar">
      <template v-if="data">
        <div class="analysis-segments" role="group" aria-label="综合分析距离阈值">
          <span>路网距离</span>
          <button v-for="option in data.options" :key="option.threshold_m" type="button" :disabled="busy"
            :aria-pressed="data.threshold_m === option.threshold_m"
            @click="selectThreshold(option.threshold_m)">{{ option.threshold_m / 1000 }} km</button>
        </div>
        <div v-if="view === 'optimization'" class="analysis-segments" role="group" aria-label="综合分析K值">
          <span>延时机构上限</span>
          <button v-for="value in data.options.find(option => option.threshold_m === data!.threshold_m)?.k_values ?? []" :key="value"
            type="button" :disabled="busy" :aria-pressed="data.k === value" @click="selectChartK(value)">K={{ value }}</button>
          <button type="button" :disabled="busy" :aria-pressed="data.k === null" @click="selectChartK(null)">仅覆盖</button>
        </div>
        <label v-if="view === 'gaps'">邻接规则 <select aria-label="缺口相邻规则" :value="data.adjacency" :disabled="busy" @change="selectAdjacency($event)"><option value="rook">共边</option><option value="queen">共边或共点</option></select></label>
      </template>
      <div class="analysis-actions">
        <span v-if="data" class="source-scenario-label" :data-mode="data.mode">{{ sourceStatus }}</span>
        <button v-if="data" class="button-primary export-analysis" type="button" :disabled="busy" @click="exportResults">导出成果</button>
        <a v-if="download" :href="download" class="button-secondary download-analysis" download>下载分析结果 ZIP</a>
        <details class="more-actions"><summary>更多</summary>
          <div>
            <button type="button" class="button-secondary" :disabled="busy" @click="importOpen = !importOpen">导入成果</button>
            <button v-if="view === 'optimization'" type="button" class="button-secondary" @click="emit('openOptimization')">资源配置优化</button>
          </div>
        </details>
      </div>
    </header>
    <p v-if="error" class="analysis-message" role="alert">{{ error }}</p>
    <p v-if="busy" class="analysis-message" role="status">正在处理分析成果…</p>
    <form v-if="importOpen" class="spatial-import" @submit.prevent="importFiles">
      <strong>导入同版本分析成果</strong>
      <label v-for="field in [['config','配置 JSON'],['comparison','模型对比结果 JSON'],['metadata','数据元信息 JSON'],['grid','人口网格 GeoJSON'],['facilities','医院点 GeoJSON（按配置）']]" :key="field[0]">
        {{ field[1] }}<input type="file" accept=".json,.geojson,application/json" :disabled="busy" @change="pickFile($event, field[0]!)" />
      </label>
      <button class="button-primary" :disabled="busy" type="submit">校验并载入</button>
    </form>
    <template v-if="data">
      <div class="spatial-summary" aria-label="核心指标">
        <div v-for="item in metrics" :key="item.label" class="analysis-metric">
          <span>{{ item.label }}</span><strong>{{ item.value }}</strong><small v-if="item.unit">{{ item.unit }}</small>
        </div>
      </div>
      <section ref="mapRegion" class="analysis-geography" aria-label="地图分析结果">
        <AnalysisMaps v-if="data.mode !== 'synthetic'" :data="data" :view="view" :selected-id="selectedId" :focus="focus"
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
        <div class="spatial-legend">
          <span v-for="key in legend" :key="key"><i :style="{ background: statusColors[key] }"></i>{{ name(key) }}</span>
          <span v-if="view === 'gaps'">虚线：缺口区域</span><span v-if="view === 'optimization'"><i class="map-hospital"></i>推荐延时机构</span>
          <span v-if="selected" class="spatial-selection" aria-live="polite">{{ selected.grid_id }} · {{ fmt(selected.pop_0_14) }} 人 · 日间{{ name(selected.day_status) }} · 夜间{{ name(selected.night_status) }}<template v-if="view === 'optimization'"> · {{ name(selected.optimization_class) }}</template></span>
        </div>
      </section>
      <div class="analysis-details">
        <details class="analysis-disclosure">
          <summary>分析详情</summary>
          <div class="analysis-detail-body result-detail">
            <dl class="detail-statistics" aria-label="核心统计指标">
              <div v-for="item in detailMetrics" :key="item.label"><dt>{{ item.label }}</dt><dd>{{ item.value }} <small v-if="item.unit && item.value !== '—'">{{ item.unit }}</small></dd></div>
            </dl>
            <ScenarioCharts v-if="view !== 'gaps'" :data="data" :view="view" :busy="busy" @select-k="selectChartK" />
            <dl v-if="view === 'daynight'" class="transition-list" aria-label="昼夜覆盖变化">
              <div v-for="row in transitionDetails" :key="row.key"><dt>{{ row.label }}</dt><dd>{{ populationText(row.population) }}</dd></div>
            </dl>
            <section v-if="view === 'gaps'" class="gap-ranking" aria-labelledby="gap-ranking-title">
              <div class="detail-heading"><h3 id="gap-ranking-title">缺口区域排名</h3>
                <input v-model="search" aria-label="搜索网格或缺口区域" placeholder="搜索区域" />
              </div>
              <div class="spatial-table-wrap"><table aria-labelledby="gap-ranking-title">
                <thead><tr><th scope="col">区域</th><th scope="col">未覆盖人口</th><th scope="col">占缺口人口</th><th scope="col">网格数</th></tr></thead>
                <tbody>
                  <tr v-for="region in regions" :key="region.region_id" :class="{ 'selected-region': focus?.kind === 'region' && focus.id === region.region_id }">
                    <th scope="row"><button type="button" @click="locateRegion(region)">{{ region.region_id }}</button></th>
                    <td>{{ populationText(region.uncovered_population) }}</td>
                    <td><div class="gap-share">
                      <span class="gap-share-track" aria-hidden="true"><i :style="{ width: (region.share_of_gap_pct ?? 0) + '%', background: statusColors.uncovered }"></i></span>
                      {{ region.share_of_gap_pct == null ? '—' : rateText(region.share_of_gap_pct) }}
                    </div></td>
                    <td>{{ region.grid_count }} 个</td>
                  </tr>
                  <tr v-if="!regions.length"><td colspan="4">{{ search ? '没有匹配区域' : '当前没有可排名的缺口区域' }}</td></tr>
                </tbody>
              </table></div>
            </section>
            <section v-if="view === 'optimization'" class="recommendations" aria-label="推荐延时机构">
              <h3>推荐延时机构</h3>
              <button v-for="f in data.selected_facilities" :key="f.id" type="button" @click="focus = { kind: 'facility', id: f.id }">{{ f.name ? `${f.name}（${f.id}）` : f.id }}<small v-if="f.district"> · {{ f.district }}</small></button>
              <span v-if="!data.selected_facilities.length">{{ data.k === 0 ? '现状基线' : data.optimization ? '该方案未推荐延时机构' : '请选择优化方案' }}</span>
            </section>
            <section class="interpretation" aria-label="结果解读">
              <h3>结果解读</h3>
              <p aria-live="polite">{{ commentary }}</p>
            </section>
            <p class="detail-status">{{ sourceStatus }}<template v-if="data.mode === 'review'"> · 供情景评估</template><template v-if="view === 'gaps'"> · 区域按空间邻接分组</template></p>
          </div>
        </details>
        <details v-if="view !== 'gaps'" class="analysis-disclosure grid-disclosure">
          <summary>网格明细（{{ data.grids.length }}）</summary>
          <div class="analysis-detail-body">
            <input v-model="search" aria-label="搜索网格或缺口区域" placeholder="搜索网格" />
            <div class="spatial-table-wrap"><table aria-label="网格明细">
              <thead><tr><th scope="col">网格</th><th scope="col">人口</th><th scope="col">{{ view === 'daynight' ? '日间' : '基线' }}</th><th scope="col">{{ view === 'daynight' ? '夜间' : '优化后' }}</th></tr></thead>
              <tbody><tr v-for="grid in filtered" :key="grid.properties.grid_id"><td><button type="button" @click="locateGrid(grid.properties.grid_id)">{{ grid.properties.grid_id }}</button></td><td>{{ fmt(grid.properties.pop_0_14) }}</td><td>{{ name(view === 'daynight' ? grid.properties.day_status : grid.properties.night_status) }}</td><td>{{ name(view === 'daynight' ? grid.properties.night_status : grid.properties.optimization_class) }}</td></tr><tr v-if="!filtered.length"><td colspan="4">没有匹配记录</td></tr></tbody>
            </table></div>
          </div>
        </details>
      </div>
    </template>
    <div v-else class="analysis-empty">
      <strong>{{ mode === 'real_validated' ? '正在连接真实分析成果' : '尚未载入合成演示' }}</strong>
      <button v-if="mode === 'synthetic_demo'" class="button-primary" :disabled="busy" @click="loadDemo">载入合成演示</button>
      <template v-else-if="!busy"><button class="button-primary" @click="loadReal">载入真实数据试算</button><button class="button-secondary" @click="requestDemo">查看本功能的合成演示</button></template>
    </div>
  </section>
</template>

<style scoped>
.integrated-analysis { display: grid; align-content: start; gap: 10px; width: 100%; }
.analysis-toolbar, .analysis-geography, .analysis-metric, .analysis-disclosure, .recommendations, .spatial-import, .analysis-empty { border: 1px solid var(--divider); border-radius: 9px; background: var(--card); }
.analysis-toolbar, .analysis-actions, .analysis-segments { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.analysis-toolbar { padding: 7px 10px; gap: 10px; min-height: 48px; }.analysis-actions { margin-left: auto; }
.analysis-toolbar :is(button,select,a,summary) { min-height: 32px; padding: 4px 9px; font-size: 13px; }
.analysis-toolbar label, .analysis-segments span { font-size: 13px; padding-right: 4px; }
.analysis-segments button, .analysis-toolbar select, .more-actions summary { color: var(--text); border: 1px solid var(--divider); border-radius: 7px; background: var(--card); }
.analysis-segments button[aria-pressed=true] { color: var(--action); background: var(--primary-soft); font-weight: 650; }
.more-actions { position: relative; }.more-actions summary { list-style: none; cursor: pointer; }.more-actions > div { position: absolute; z-index: 12; right: 0; display: grid; min-width: 145px; gap: 4px; padding: 6px; background: var(--card); border: 1px solid var(--divider); border-radius: 7px; }
.source-scenario-label { padding: 4px 8px; border-radius: 6px; color: var(--action); background: var(--primary-soft); font-size: 12px; white-space: nowrap; }
.source-scenario-label[data-mode=review] { color: #765322; background: #faf0dc; }
.spatial-summary { display: flex; gap: 10px; }.analysis-metric { flex: 1 0 0; min-width: 0; padding: 8px 12px; min-height: 64px; }
.analysis-metric span { display: block; color: var(--text-muted); font-size: 13px; }.analysis-metric strong { color: var(--heading); font-size: 24px; font-variant-numeric: tabular-nums; }.analysis-metric small { margin-left: 6px; color: var(--text-muted); font-size: 12px; }
.analysis-geography { padding: 8px; min-width: 0; }
.spatial-maps { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }.spatial-maps.single { grid-template-columns: 1fr; }
.spatial-maps figure { margin: 0; border: 1px solid var(--divider); border-radius: 6px; min-width: 0; }.spatial-maps figcaption { padding: 8px 10px; font-size: 13px; }
.spatial-maps svg { display: block; width: 100%; height: clamp(310px, calc(100svh - 395px), 640px); background: var(--surface-soft); }
.spatial-grid { stroke: white; stroke-width: 1px; cursor: pointer; }.spatial-grid.selected, .spatial-grid:focus { stroke: #153552; stroke-width: 3px; }.spatial-region { fill: none; stroke: #843e52; stroke-width: 2px; stroke-dasharray: 5 3; pointer-events: none; }
.spatial-legend { display: flex; flex-wrap: wrap; align-items: center; gap: 7px 13px; padding: 7px 4px 0; color: var(--text-muted); font-size: 12px; }.spatial-legend span { display: inline-flex; align-items: center; gap: 5px; }.spatial-legend i { width: 10px; height: 10px; border-radius: 2px; }.spatial-legend .map-hospital { background: #173d66; border-radius: 50%; }.spatial-selection { color: var(--heading); margin-left: auto; }
.recommendations { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; border: 0; }.recommendations button { color: var(--action); border: 1px solid var(--divider); border-radius: 6px; background: var(--card); padding: 5px 8px; }.recommendations small { color: var(--text-muted); }
.analysis-details { display: grid; gap: 8px; }.analysis-disclosure summary { padding: 8px 10px; font-weight: 650; cursor: pointer; font-size: 13px; }
.analysis-detail-body { padding: 0 12px 10px; font-size: 13px; }.analysis-detail-body p { margin: 4px 0; }.analysis-detail-body input { min-height: 30px; padding: 5px 7px; margin-bottom: 6px; border: 1px solid var(--divider); border-radius: 6px; } .result-detail { display: grid; gap: 14px; }
.result-detail h3 { margin: 0; color: var(--heading); font-size: 15px; }
.detail-statistics, .transition-list { margin: 0; display: grid; gap: 5px 12px; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); }
.detail-statistics div, .transition-list div { padding: 7px 0; border-bottom: 1px solid var(--divider); }
.detail-statistics dt, .transition-list dt { color: var(--text-muted); }
.detail-statistics dd, .transition-list dd { margin: 0; color: var(--heading); font-weight: 650; font-variant-numeric: tabular-nums; }
.detail-statistics dd { font-size: 20px; }.detail-statistics small { font-size: 13px; }
.detail-heading { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.detail-heading input { margin-bottom: 6px; }
.interpretation p { color: var(--text); line-height: 1.7; }
.detail-status { color: var(--text-muted); }
.gap-ranking th button { color: var(--action); border: 0; background: transparent; text-align: left; }
.gap-ranking tbody th { position: static; }.selected-region { background: var(--primary-soft); }
.gap-share { display: flex; align-items: center; gap: 7px; font-variant-numeric: tabular-nums; }
.gap-share-track { display: block; width: min(40%, 115px); overflow: hidden; height: 6px; border-radius: 20px; background: var(--surface-soft); }
.gap-share-track i { display: block; height: 100%; }

.spatial-table-wrap { max-height: 250px; overflow: auto; border: 1px solid var(--divider); border-radius: 6px; }table { width: 100%; border-collapse: collapse; text-align: left; font-size: 13px; }th,td { padding: 7px; border-bottom: 1px solid var(--divider); }th { position: sticky; top: 0; background: var(--surface-soft); }td button { background: transparent; border: 0; color: var(--action); }
.analysis-message { padding: 6px 10px; margin: 0; color: var(--text-muted); font-size: 13px; }.analysis-message[role=alert] { color: #9a3533; }
.spatial-import, .analysis-empty { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; padding: 10px; font-size: 13px; }.spatial-import label { display: grid; gap: 4px; }
</style>
