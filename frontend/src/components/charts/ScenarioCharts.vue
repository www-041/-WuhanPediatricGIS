<script setup lang="ts">
import { computed } from 'vue'
import { statusColors, type SpatialResult } from '../../api/spatialAnalysis'
import { optimizationRows, populationText, rateText } from '../analysisInsights'
import TrendChart from './TrendChart.vue'

const props = defineProps<{ data: SpatialResult; view: 'daynight' | 'optimization'; busy: boolean }>()
const emit = defineEmits<{ selectK: [k: number] }>()

const dayNight = computed(() => (['14:00', '21:00'] as const).map(time => {
  const stats = props.data.coverage[time]
  return {
    time,
    total: stats.total_population,
    segments: [
      { label: '已覆盖', value: stats.covered_population, color: statusColors.covered },
      { label: '未覆盖', value: stats.uncovered_population, color: statusColors.uncovered },
      { label: '未知', value: stats.unknown_population, color: statusColors.unknown },
    ],
  }
}))
const trend = computed(() => optimizationRows(props.data.optimization_trend ?? []))
</script>

<template>
  <section class="scenario-chart" :aria-label="view === 'daynight' ? '昼夜覆盖统计图' : '优化收益统计图'">
    <h3>{{ view === 'daynight' ? '昼夜人口覆盖' : '累计新增覆盖人口（人）' }}</h3>
    <template v-if="view === 'daynight'">
      <div v-for="row in dayNight" :key="row.time" class="stack-row">
        <strong>{{ row.time }}</strong>
        <div>
          <div class="stack" aria-hidden="true">
            <i v-for="segment in row.segments" :key="segment.label"
              :style="{ width: (row.total && segment.value != null ? segment.value / row.total * 100 : 0) + '%', background: segment.color }"></i>
          </div>
          <div class="stack-legend">
            <span v-for="segment in row.segments" :key="segment.label">
              <i :style="{ background: segment.color }" aria-hidden="true"></i>{{ segment.label }} {{ populationText(segment.value) }}
            </span>
          </div>
        </div>
      </div>
    </template>
    <template v-else>
      <template v-if="trend.length">
        <div class="optimization-result-chart" :style="{ '--gain-color': statusColors.gained }">
          <TrendChart :points="trend" :active="data.k" :busy="busy" interactive @select="emit('selectK', $event)" />
        </div>
        <table class="trend-table" aria-label="不同 K 值的覆盖率与相邻方案收益">
          <thead><tr><th scope="col">方案</th><th scope="col">覆盖率</th><th scope="col">较上一方案新增覆盖</th></tr></thead>
          <tbody>
            <tr v-for="row in trend" :key="row.k" :class="{ current: row.k === data.k }">
              <th scope="row">K={{ row.k }}</th><td>{{ rateText(row.rate) }}</td><td>{{ populationText(row.increment) }}</td>
            </tr>
          </tbody>
        </table>
      </template>
      <p v-else class="empty">当前成果暂无可比较的 K 值序列。</p>
    </template>
  </section>
</template>

<style scoped>
.scenario-chart { min-width: 0; }
h3 { margin: 0 0 10px; color: var(--heading); font-size: 16px; }
.empty { margin: 8px 0 0; color: var(--text-muted); }
.stack-row { display: grid; grid-template-columns: 48px minmax(0, 1fr); gap: 10px; margin-top: 10px; color: var(--text); }
.stack { display: flex; height: 14px; overflow: hidden; border-radius: 999px; background: var(--surface-soft); }
.stack i { display: block; height: 100%; }
.stack-legend { display: flex; flex-wrap: wrap; gap: 4px 14px; margin-top: 6px; }
.stack-legend span { display: inline-flex; align-items: center; gap: 5px; }
.stack-legend i { width: 9px; height: 9px; border-radius: 2px; }
.optimization-result-chart :deep(.bar) { background: color-mix(in srgb, var(--gain-color) 68%, white); }
.optimization-result-chart :deep(.active .bar) { background: var(--gain-color); }
.trend-table { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; text-align: right; }
.trend-table :is(th, td) { padding: 7px; border-bottom: 1px solid var(--divider); }
.trend-table th:first-child { text-align: left; }
.trend-table .current { background: var(--primary-soft); }
</style>
