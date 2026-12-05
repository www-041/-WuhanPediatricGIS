<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { DataMode, DataStatus, Facility } from '../types/api'
import type { ReferenceStatus } from '../api/reference'
import type { PageId } from '../types/nav'
import MapCanvas from '../components/MapCanvas.vue'
import FacilityCharts from '../components/charts/FacilityCharts.vue'

const props = defineProps<{
  mode: DataMode
  status: DataStatus
  reference: ReferenceStatus | null
  isReady: boolean
  referenceReady: boolean
  facilities: Facility[]
  facilityLoading: boolean
  facilityLoaded: boolean
  facilityError: string
}>()
const emit = defineEmits<{ navigate: [page: PageId] }>()
const focused = ref<Facility | null>(null)
const number = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 1 })
const fmt = (value: number | undefined) => value == null ? '—' : number.format(value)
const counts = computed(() => props.reference?.counts ?? {})
const cards = computed(() => [
  { label: '医疗机构', value: counts.value.facilities ?? (props.facilityLoaded ? props.facilities.length : undefined), unit: '家' },
  { label: '儿童人口', value: props.reference?.population_total, unit: '人 · 栅格估计' },
  { label: '人口需求网格', value: counts.value.population, unit: '个' },
  { label: '机动车道路', value: counts.value.roads, unit: '条' },
])
watch(() => [props.mode, props.status.dataset_version], () => { focused.value = null })
function select(id: string) {
  focused.value = props.facilities.find(item => item.facility_id === id) ?? null
}
</script>

<template>
  <div class="overview-page">
    <section class="overview-metrics" aria-label="研究区核心指标">
      <article v-for="card in cards" :key="card.label">
        <h2>{{ card.label }}</h2><strong>{{ fmt(card.value) }}</strong> <small>{{ card.unit }}</small>
      </article>
    </section>
    <div class="overview-workspace">
      <section class="dashboard-map overview-map">
        <header><h2>研究区空间分布</h2><button class="button-secondary" type="button" @click="emit('navigate', 'spatial')">进入空间分析</button></header>
        <MapCanvas :mode="mode" :data-ready="isReady" :data-version="status.dataset_version ?? reference?.dataset_version" :reference-ready="referenceReady"
          time="14:00" :threshold="3000" :reference-research-zone="Boolean(reference?.counts.research_zone)"
          :reference-demand-points="Boolean(reference?.counts.population_points_layer)" :reference-road-access="Boolean(reference?.counts.access_points && reference?.counts.access_lines)"
          :scroll-zoom="false" :coverage-active="false" :selected-facility-ids="[]" :focused-facility="focused" @facility-selected="select" />
        <div v-if="focused" class="overview-detail">
          <button type="button" aria-label="关闭机构详情" @click="focused = null">×</button>
          <strong>{{ focused.name }}</strong>
          <span>{{ focused.district ?? '行政区待核实' }} · 14:00 {{ focused.out14 === '1' ? '开放' : focused.out14 === '0' ? '未开放' : '未知' }}</span>
        </div>
      </section>
      <FacilityCharts :facilities="facilities" :loading="facilityLoading" :loaded="facilityLoaded" :error="facilityError" />
    </div>
  </div>
</template>

<style scoped>
.overview-page { padding: 16px 20px 20px; }
.overview-metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin-bottom: 16px; }
.overview-metrics article { padding: 14px 16px; border: 1px solid var(--divider); border-radius: 10px; background: var(--card); }
h2 { margin: 0; color: var(--heading); font-size: 16px; font-weight: 650; }
.overview-metrics h2, small { color: var(--text-muted); font-size: 13px; }
.overview-metrics strong { font-size: clamp(23px, 2.2vw, 32px); color: var(--heading); line-height: 1.65; font-variant-numeric: tabular-nums; }
.overview-workspace { display: grid; grid-template-columns: minmax(0, 1.6fr) minmax(285px, 1fr); gap: 16px; }
.overview-map { position: relative; min-height: clamp(480px, calc(100svh - 200px), 770px); border-radius: 10px; box-shadow: none; }
.overview-map header { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 9px 14px; background: var(--card); border-bottom: 1px solid var(--divider); }
.overview-map header button { min-height: 36px; padding: 0 10px; }
.overview-map :deep(.map-frame) { flex: 1; min-height: 380px; }
.overview-detail { position: absolute; z-index: 6; top: 10px; right: 148px; display: grid; gap: 4px; padding: 10px 28px 10px 12px; background: var(--card); border: 1px solid var(--divider); border-radius: 8px; }
.overview-detail span { font-size: 12px; color: var(--text-muted); }
.overview-detail button { position: absolute; top: 1px; right: 4px; border: 0; background: transparent; }
@media (max-width: 850px) { .overview-workspace { grid-template-columns: 1fr; }.overview-metrics { grid-template-columns: repeat(2, 1fr); } }
</style>
