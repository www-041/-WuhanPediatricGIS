<script setup lang="ts">
import { computed } from 'vue'
import type { Facility } from '../../types/api'

const props = defineProps<{ facilities: Facility[]; loading: boolean; loaded: boolean; error: string }>()
const districts = computed(() => {
  const counts = new Map<string, number>()
  for (const item of props.facilities) {
    const district = item.district?.trim() || '行政区未知'
    counts.set(district, (counts.get(district) ?? 0) + 1)
  }
  return Array.from(counts, ([name, count]) => ({ name, count }))
    .sort((a, b) => b.count - a.count || a.name.localeCompare(b.name, 'zh-CN'))
})
const hours = computed(() => (['14:00', '21:00'] as const).map(time => {
  const values = props.facilities.map(item => time === '14:00' ? item.out14 : item.out21)
  const open = values.filter(value => value === '1').length
  const closed = values.filter(value => value === '0').length
  const total = values.length
  return { time, open, closed, unknown: total - open - closed, total, rate: total ? 100 * open / total : 0 }
}))
</script>

<template>
  <section class="facility-charts" aria-label="医疗机构统计">
    <article class="chart-card">
      <h2>昼夜门诊开放情况</h2>
      <p v-if="loading || !loaded" class="chart-message" role="status">{{ error || (loading ? '正在读取机构名录…' : '机构名录待接入') }}</p>
      <template v-else>
        <div v-for="row in hours" :key="row.time" class="time-row">
          <div class="time-label"><strong>{{ row.time }}</strong><b>{{ row.open }} / {{ row.total }} 家 · {{ row.rate.toFixed(1) }}%</b></div>
          <div class="bar-track" aria-hidden="true"><i class="open" :style="{ width: row.rate + '%' }" /><i class="closed" :style="{ width: (row.total ? 100 * row.closed / row.total : 0) + '%' }" /></div>
          <small>开放 {{ row.open }} · 未开放 {{ row.closed }} · 未知 {{ row.unknown }}</small>
        </div>
      </template>
    </article>
    <article class="chart-card">
      <h2>医疗机构地区分布</h2>
      <ol v-if="districts.length" class="district-bars">
        <li v-for="district in districts" :key="district.name">
          <span>{{ district.name }}</span><span class="bar-track" aria-hidden="true"><i class="open" :style="{ width: (district.count / districts[0]!.count * 100) + '%' }" /></span><b>{{ district.count }} 家</b>
        </li>
      </ol>
      <p v-else class="chart-message">{{ loaded ? '暂无机构' : '待名录载入' }}</p>
    </article>
  </section>
</template>

<style scoped>
.facility-charts { display: flex; flex-direction: column; gap: 12px; min-width: 0; }
.chart-card { padding: 15px; background: var(--card); border: 1px solid var(--divider); border-radius: 10px; }
h2 { margin: 0; color: var(--heading); font-size: 16px; }
.chart-message, small { color: var(--text-muted); font-size: 13px; }
.time-row { display: grid; gap: 6px; margin-top: 12px; }
.time-label { display: flex; justify-content: space-between; gap: 8px; font-size: 14px; }
.district-bars { display: grid; gap: 7px; margin: 12px 0 0; padding: 0; list-style: none; }
.district-bars li { display: grid; grid-template-columns: 5.6em minmax(0, 1fr) 3.4em; align-items: center; gap: 8px; font-size: 13px; }
.district-bars b { text-align: right; white-space: nowrap; }
.bar-track { display: flex; height: 8px; overflow: hidden; border-radius: 99px; background: #e8ded0; }
.bar-track i { display: block; height: 100%; }
.open { background: var(--action); }.closed { background: #b5bfc0; }
</style>
