<script setup lang="ts">
import { computed } from 'vue'
import type { AnalysisView, SpatialResult } from '../../api/spatialAnalysis'
import TrendChart from './TrendChart.vue'

const props = defineProps<{ data: SpatialResult; view: AnalysisView; busy: boolean; selectedId: string }>()
const emit = defineEmits<{ selectK: [k: number]; selectGrid: [id: string] }>()
const format = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 1 })
const source = computed(() => ({ synthetic: '合成测试', review: '真实数据试算', formal: '已验收结果' }[props.data.mode]))
const dayNight = computed(() => (['14:00', '21:00'] as const).map(time => {
  const stats = props.data.coverage[time]
  return {
    time,
    total: stats.total_population,
    segments: [
      { label: '已覆盖', value: stats.covered_population, color: 'var(--chart-open)' },
      { label: '未覆盖', value: stats.uncovered_population, color: 'var(--chart-closed)' },
      { label: '未知', value: stats.unknown_population ?? 0, color: 'var(--chart-unknown)' },
    ],
  }
}))
const trend = computed(() => props.data.optimization_trend ?? [])
const regions = computed(() => props.data.regions.slice(0, 6))
const maxGap = computed(() => Math.max(1, ...regions.value.map(region => region.uncovered_population)))
</script>

<template>
  <section class="scenario-chart" :aria-label="view === 'daynight' ? '昼夜覆盖统计图' : view === 'gaps' ? '缺口地区统计图' : '优化覆盖率统计图'">
    <div class="chart-header">
      <h3>{{ view === 'daynight' ? '昼夜儿童人口覆盖' : view === 'gaps' ? '夜间缺口人口排名' : '夜间优化覆盖率' }}</h3>
      <span>{{ source }} · {{ format.format(data.threshold_m / 1000) }} km</span>
    </div>
    <template v-if="view === 'daynight'">
      <div v-for="row in dayNight" :key="row.time" class="stack-row">
        <strong>{{ row.time }}</strong>
        <div>
          <div class="stack" aria-hidden="true">
            <i v-for="segment in row.segments" :key="segment.label"
              :style="{ width: (row.total ? segment.value / row.total * 100 : 0) + '%', background: segment.color }"></i>
          </div>
          <div class="stack-legend">
            <span v-for="segment in row.segments" :key="segment.label">
              <i :style="{ background: segment.color }" aria-hidden="true"></i>{{ segment.label }} {{ format.format(segment.value) }} 人
            </span>
          </div>
        </div>
      </div>
    </template>
    <template v-else-if="view === 'gaps'">
      <p v-if="!regions.length" class="empty">当前情景没有可排名的缺口区域。</p>
      <ol v-else class="gap-bars">
        <li v-for="region in regions" :key="region.region_id">
          <button type="button" :aria-pressed="region.grid_ids.split(';').includes(selectedId)"
            @click="emit('selectGrid', region.grid_ids.split(';')[0]!)">
            <span>{{ region.region_id }}</span>
            <span class="gap-track" aria-hidden="true"><i :style="{ width: (region.uncovered_population / maxGap * 100) + '%' }"></i></span>
            <b>{{ format.format(region.uncovered_population) }} 人</b>
          </button>
        </li>
      </ol>
      <p v-if="regions.length" class="empty">显示前 {{ regions.length }} 个区域。选择条形可在地图上高亮该区域的首个网格。</p>
    </template>
    <template v-else>
      <TrendChart v-if="trend.length" :points="trend" :active="data.k" :busy="busy" @select="emit('selectK', $event)" />
      <p v-else class="empty">当前成果暂无可比较的 K 值序列。</p>
    </template>
  </section>
</template>

<style scoped>
.scenario-chart { margin: 12px 0; padding: 14px; border: 1px solid var(--card-border); border-radius: 16px; background: var(--card); }
.chart-header { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline; gap: 4px 12px; margin-bottom: 12px; }
h3 { margin: 0; color: var(--heading); font-size: 16px; }
.chart-header span, .empty { color: var(--text-muted); font-size: 13px; }
.empty { margin: 8px 0 0; }
.stack-row { display: grid; grid-template-columns: 48px minmax(0, 1fr); gap: 8px; margin-top: 10px; color: var(--text); font-size: 13px; }
.stack { display: flex; height: 14px; overflow: hidden; border-radius: 99px; background: var(--surface-soft); }
.stack i { display: block; }
.stack-legend { display: flex; flex-wrap: wrap; gap: 4px 12px; margin-top: 5px; }
.stack-legend span { display: inline-flex; align-items: center; gap: 5px; }
.stack-legend i { width: 8px; height: 8px; border-radius: 2px; }
.gap-bars { display: grid; gap: 5px; margin: 0; padding: 0; list-style: none; }
.gap-bars button { display: grid; grid-template-columns: auto minmax(0, 1fr) 7em; align-items: center; gap: 10px; width: 100%; min-height: 40px; padding: 6px 8px; border: 0; border-radius: 8px; background: var(--surface-soft); color: var(--text); font-size: 13px; text-align: left; }
.gap-bars button[aria-pressed=true], .gap-bars button:hover { background: var(--primary-soft); }
.gap-bars b { text-align: right; }
.gap-track { display: block; height: 9px; overflow: hidden; border-radius: 99px; background: var(--divider); }
.gap-track i { display: block; height: 100%; border-radius: inherit; background: var(--chart-closed); }
</style>
