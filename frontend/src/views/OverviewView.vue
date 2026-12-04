<script setup lang="ts">
import { computed } from 'vue'
import type { DataMode, DataStatus, Facility } from '../types/api'
import type { ReferenceStatus } from '../api/reference'
import type { PageId } from '../types/nav'
import MapCanvas from '../components/MapCanvas.vue'
import StatusBadge from '../components/ui/StatusBadge.vue'
import FacilityCharts from '../components/charts/FacilityCharts.vue'

const props = defineProps<{
  mode: DataMode
  status: DataStatus
  reference: ReferenceStatus | null
  version?: string
  isReady: boolean
  referenceReady: boolean
  facilities: Facility[]
}>()
const emit = defineEmits<{ navigate: [page: PageId] }>()

const fmt = (value: number | null | undefined) =>
  value == null ? null : new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 1 }).format(value)

const counts = computed(() => props.reference?.counts ?? {})
const chartFacilities = computed(() => props.facilities.filter(facility => facility.is_synthetic === (props.mode === 'synthetic_demo')))
const chartSource = computed(() => props.mode === 'synthetic_demo' ? '合成测试' : props.isReady ? '已验收机构名录' : '团队参考名录')
const stateMeta = computed(() => {
  if (props.mode === 'synthetic_demo') return { variant: 'synthetic' as const, label: '合成测试数据' }
  if (props.status.state === 'ready') return { variant: 'accepted' as const, label: '正式数据已验收' }
  if (props.status.state === 'invalid') return { variant: 'failed' as const, label: '数据加载失败' }
  return { variant: 'pending' as const, label: '正式数据待验收' }
})

const pipeline = [
  { step: '01', title: '数据清洗', desc: '机构名录 · WorldPop 儿童人口 · OSM 道路' },
  { step: '02', title: '路网分析', desc: 'MapGIS 拓扑与最短道路距离 OD' },
  { step: '03', title: '覆盖评价', desc: '人口加权时空可达性计算' },
  { step: '04', title: 'MCLP 优化', desc: '夜间延时机构最大覆盖选址' },
  { step: '05', title: '成果输出', desc: 'MapGIS 专题图与 WebGIS 系统' },
]
const dimensions = [
  '儿科医疗机构空间分布与服务分析',
  '儿童人口空间分布与医疗需求分析',
  '道路网络与 OD 距离分析',
  '昼夜医疗服务可达性评价',
  '基于 MCLP 的医疗资源配置优化',
  'MapGIS 专题成果展示',
]
</script>

<template>
  <div class="dashboard overview-dashboard">
    <div class="dashboard-middle">
      <!-- 项目介绍 -->
      <div class="panel-card intro-card">
        <p class="card-kicker">武昌区儿童医疗资源空间可达性与优化分析平台</p>
        <h2 class="overview-title">研究概览</h2>
        <p class="overview-desc">围绕儿童医疗服务空间分布与交通可达性，开展人口加权覆盖评价和 MCLP 选址优化。{{ mode === 'real_validated' && isReady ? '研究区为武昌区（含石洞街道飞地），路网含 5 公里外扩范围。' : '研究边界以相应数据批次为准。' }}</p>
        <div class="hero-tags">
          <span>工作日 14:00 / 21:00</span>
          <span>普通儿科门诊</span>
          <StatusBadge :variant="stateMeta.variant" :label="stateMeta.label" />
        </div>
      </div>

      <!-- 统计卡片 2×2 -->
      <div class="stat-grid">
        <div class="mini-stat"><span class="mini-stat-label">医疗机构</span><strong>{{ fmt(counts.facilities) ?? '待接入' }}</strong><small>家</small></div>
        <div class="mini-stat"><span class="mini-stat-label">人口需求点</span><strong>{{ fmt(counts.population) ?? '待接入' }}</strong><small>个</small></div>
        <div class="mini-stat"><span class="mini-stat-label">机动车道路</span><strong>{{ fmt(counts.roads) ?? '待接入' }}</strong><small>条</small></div>
        <div class="mini-stat"><span class="mini-stat-label">栅格儿童人口</span><strong>{{ fmt(reference?.population_total) ?? '待接入' }}</strong><small>人 · 栅格估计</small></div>
      </div>

      <!-- 研究流程 -->
      <div class="panel-card">
        <p class="card-kicker">Pipeline</p>
        <h3 class="card-title">研究技术路线</h3>
        <ol class="pipeline">
          <li v-for="item in pipeline" :key="item.step">
            <span class="pipeline-step">{{ item.step }}</span>
            <span class="pipeline-copy"><strong>{{ item.title }}</strong><small>{{ item.desc }}</small></span>
          </li>
        </ol>
      </div>

      <!-- 分析维度 -->
      <div class="panel-card">
        <p class="card-kicker">Dimensions</p>
        <h3 class="card-title">研究分析维度</h3>
        <ul class="dimension-list">
          <li v-for="(dim, index) in dimensions" :key="dim"><span class="dimension-index">{{ String(index + 1).padStart(2, '0') }}</span>{{ dim }}</li>
        </ul>
      </div>
    </div>

    <div class="overview-visuals">
      <FacilityCharts :facilities="chartFacilities" :source="chartSource" />
      <section class="dashboard-map">
        <div class="map-toolbar">
          <span class="map-heading-icon">⌖</span>
          <div><strong>研究区空间预览</strong><small>{{ referenceReady ? '真实医院、人口网格与机动车道路' : '正式专题图层待接入' }}</small></div>
        </div>
        <MapCanvas
          :mode="mode" :data-ready="isReady" :reference-ready="referenceReady" time="14:00" :threshold="3000"
          :reference-research-zone="referenceReady && Boolean(reference?.counts.research_zone)" :reference-demand-points="referenceReady && Boolean(reference?.counts.population_points_layer)"
          :reference-road-access="referenceReady && Boolean(reference?.counts.access_points && reference?.counts.access_lines)"
          :coverage-active="false" :selected-facility-ids="[]" :active="true"
        />
        <div class="overview-map-cta">
          <p>{{ mode === 'real_validated' && isReady ? '正式数据 · 可运行覆盖与优化' : referenceReady ? '团队参考图层' : 'OpenLayers 动态地图' }}</p>
          <button class="btn btn-primary btn-sm" type="button" @click="emit('navigate', 'spatial')">进入空间分析 ›</button>
        </div>
      </section>
    </div>
  </div>
</template>

<style scoped>
.overview-visuals { display: grid; align-content: start; gap: 12px; min-width: 0; }
.overview-visuals .dashboard-map { height: 600px; }
@media (max-width: 760px) {
  .overview-dashboard { grid-template-columns: minmax(0, 1fr); }
  .overview-dashboard > .dashboard-middle { display: flex; }
  .overview-visuals { grid-row: 1; }
  .overview-visuals .dashboard-map { grid-row: auto; height: 530px; }
}
.panel-card { padding: 16px 18px; border: 1px solid var(--card-border); border-radius: 18px; background: var(--card); box-shadow: var(--shadow-sm); }
.card-kicker { margin: 0 0 4px; color: var(--kicker); font-size: 10px; font-weight: 700; letter-spacing: .12em; text-transform: uppercase; }
.card-title { margin: 0; color: var(--heading); font-size: 15px; font-weight: 700; }
.intro-card { background: var(--card); }
.overview-title { margin: 0 0 8px; color: var(--heading); font-size: 22px; font-weight: 700; letter-spacing: -.01em; }
.overview-desc { margin: 0; color: var(--text-muted); font-size: 12px; line-height: 1.7; }
.hero-tags { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 12px; }
.hero-tags > span:not(.status-badge) { padding: 5px 10px; border: 1px solid var(--divider); border-radius: 999px; color: var(--text); background: var(--surface-soft); font-size: 11px; }

.stat-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.mini-stat { padding: 14px 15px; border: 1px solid var(--card-border); border-radius: 16px; background: var(--card); box-shadow: var(--shadow-sm); }
.mini-stat:nth-child(1) { background: var(--accent-green); }
.mini-stat:nth-child(2) { background: var(--accent-yellow); }
.mini-stat:nth-child(4) { background: var(--accent-blue); }
.mini-stat-label { display: block; margin-bottom: 7px; color: var(--text); font-size: 12px; font-weight: 650; }
.mini-stat strong { color: var(--heading); font-size: 22px; font-weight: 700; letter-spacing: -.02em; font-variant-numeric: tabular-nums; }
.mini-stat small { display: block; margin-top: 4px; color: var(--text-muted); font-size: 11px; }

.pipeline { display: flex; flex-direction: column; gap: 8px; margin: 14px 0 0; padding: 0; list-style: none; }
.pipeline li { display: flex; align-items: center; gap: 11px; }
.pipeline-step { display: grid; width: 28px; height: 28px; flex: 0 0 auto; place-items: center; border-radius: 9px; color: var(--on-accent); background: var(--primary); font-size: 10px; font-weight: 700; }
.pipeline-copy { display: flex; flex-direction: column; gap: 2px; }
.pipeline-copy strong { color: var(--heading); font-size: 12px; }
.pipeline-copy small { color: var(--text-muted); font-size: 10px; }

.dimension-list { margin: 12px 0 0; padding: 0; list-style: none; }
.dimension-list li { display: flex; align-items: center; gap: 10px; padding: 9px 0; border-bottom: 1px solid var(--divider); color: var(--text); font-size: 12px; }
.dimension-list li:last-child { border-bottom: 0; }
.dimension-index { color: var(--text-muted); font-size: 10px; font-weight: 700; }

.map-toolbar { display: flex; align-items: center; gap: 9px; padding: 10px 14px; border-bottom: 1px solid var(--divider); background: var(--card); }
.map-heading-icon { display: grid; width: 28px; height: 28px; place-items: center; border-radius: 8px; color: var(--on-accent); background: var(--spring-highlight); font-size: 14px; }
.map-toolbar strong { color: var(--heading); font-size: 12px; }
.map-toolbar small { color: var(--text-muted); font-size: 10px; }
.map-toolbar div { display: flex; flex-direction: column; gap: 2px; }

.overview-map-cta { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 9px 14px; border-top: 1px solid var(--divider); background: var(--card); }
.overview-map-cta p { margin: 0; color: var(--text-muted); font-size: 11px; }
.overview-map-cta button { flex-shrink: 0; }
</style>
