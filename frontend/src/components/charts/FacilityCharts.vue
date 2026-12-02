<script setup lang="ts">
import { computed, ref } from 'vue'
import type { Facility, ScenarioTime } from '../../types/api'

const props = defineProps<{ facilities: Facility[]; source: string }>()
const time = ref<ScenarioTime>('14:00')
const number = new Intl.NumberFormat('zh-CN')

const districts = computed(() => {
  const counts = new Map<string, number>()
  for (const facility of props.facilities) {
    const district = facility.district?.trim() || '行政区未知'
    counts.set(district, (counts.get(district) ?? 0) + 1)
  }
  return Array.from(counts, ([name, count]) => ({ name, count }))
    .sort((a, b) => b.count - a.count || a.name.localeCompare(b.name, 'zh-CN'))
})

const segments = computed(() => {
  const segments = [
    { label: '开放', color: 'var(--chart-open)', count: 0 },
    { label: '未开放', color: 'var(--chart-closed)', count: 0 },
    { label: '未知', color: 'var(--chart-unknown)', count: 0 },
  ] as const
  let open = 0, closed = 0
  for (const item of props.facilities) {
    const value = time.value === '14:00' ? item.out14 : item.out21
    if (value === '1') open++
    if (value === '0') closed++
  }
  return segments.map((segment, index) => ({
    ...segment, count: [open, closed, props.facilities.length - open - closed][index]!,
  }))
})

const ring = computed(() => {
  const total = props.facilities.length
  if (!total) return 'var(--surface-soft)'
  let offset = 0
  const stops = segments.value.filter(segment => segment.count > 0).map(segment => {
    const start = offset
    offset += segment.count / total * 100
    return `${segment.color} ${start}% ${Math.min(100, offset)}%`
  })
  return `conic-gradient(${stops.join(', ')})`
})
</script>

<template>
  <section class="facility-charts" aria-label="医疗机构统计">
    <article class="chart-card">
      <header><h2>医疗机构地区分布</h2><p>{{ source }} · 按机构所在区统计</p></header>
      <ol v-if="districts.length" class="district-bars">
        <li v-for="district in districts" :key="district.name">
          <span>{{ district.name }}</span>
          <span class="bar-track" aria-hidden="true"><i :style="{ width: (district.count / districts[0]!.count * 100) + '%' }"></i></span>
          <b>{{ number.format(district.count) }} 家</b>
        </li>
      </ol>
      <p v-else class="empty">机构名录就绪后显示地区分布。</p>
    </article>
    <article class="chart-card">
      <header><h2>普通儿科门诊状态</h2><p>工作日 · 按当前时段的来源记录</p></header>
      <div class="times" role="group" aria-label="门诊统计时段">
        <button v-for="option in (['14:00', '21:00'] as const)" :key="option" type="button"
          :aria-pressed="time === option" @click="time = option">{{ option }}</button>
      </div>
      <template v-if="facilities.length">
        <div class="ring" :style="{ background: ring }" aria-hidden="true">
          <div><strong>{{ segments[0]!.count }}</strong><span>开放机构</span></div>
        </div>
        <ul class="ring-legend" aria-live="polite">
          <li v-for="segment in segments" :key="segment.label">
            <i :style="{ background: segment.color }" aria-hidden="true"></i>
            <span>{{ segment.label }}</span><b>{{ segment.count }} 家</b>
          </li>
        </ul>
      </template>
      <p v-else class="empty">机构名录就绪后显示门诊状态。</p>
    </article>
  </section>
</template>

<style scoped>
.facility-charts { display: grid; grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr); gap: 12px; min-width: 0; }
.chart-card { min-width: 0; padding: 16px; border: 1px solid var(--card-border); border-radius: var(--radius-lg); background: var(--card); }
h2 { margin: 0; color: var(--heading); font-size: 16px; }
header p, .empty { margin: 5px 0 0; color: var(--text-muted); font-size: 13px; }
.district-bars { display: grid; gap: 9px; max-height: 255px; margin: 16px 0 0; padding: 0; overflow: auto; list-style: none; }
.district-bars li { display: grid; grid-template-columns: minmax(4.3em, auto) minmax(0, 1fr) 3.8em; align-items: center; gap: 8px; color: var(--text); font-size: 13px; }
.district-bars b { text-align: right; white-space: nowrap; }
.bar-track { display: block; height: 9px; overflow: hidden; border-radius: 99px; background: var(--surface-soft); }
.bar-track i { display: block; height: 100%; border-radius: inherit; background: var(--chart-line); }
.times { display: flex; gap: 5px; margin: 10px 0; padding: 4px; border-radius: 12px; background: var(--surface-soft); }
.times button { flex: 1; min-height: 36px; border: 0; border-radius: 8px; background: transparent; color: var(--text); font-weight: 700; }
.times button[aria-pressed=true] { background: var(--primary); }
.ring { display: grid; place-items: center; width: 108px; aspect-ratio: 1; margin: 10px auto; border-radius: 50%; }
.ring div { display: grid; place-content: center; width: 72%; height: 72%; border-radius: 50%; background: var(--card); color: var(--heading); text-align: center; }
.ring strong { font-size: 24px; line-height: 1.15; }
.ring span { font-size: 12px; }
.ring-legend { display: grid; gap: 4px; margin: 0; padding: 0; list-style: none; }
.ring-legend li { display: grid; grid-template-columns: 9px 1fr auto; align-items: center; gap: 8px; color: var(--text); font-size: 12px; }
.ring-legend i { height: 9px; border-radius: 3px; }
@media (max-width: 650px) {
  .facility-charts { grid-template-columns: minmax(0, 1fr); }
}
</style>
