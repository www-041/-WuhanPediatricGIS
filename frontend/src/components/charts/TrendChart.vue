<script setup lang="ts">
import { computed } from 'vue'
import type { OptimizationTrendPoint } from '../../api/spatialAnalysis'

const props = defineProps<{ points: OptimizationTrendPoint[]; active: number | null; busy?: boolean; interactive?: boolean }>()
const emit = defineEmits<{ select: [k: number] }>()
const number = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 1 })
const gain = computed(() => {
  const baseline = props.points.find(point => point.k === 0)
  if (!baseline) return []
  return [...props.points].sort((a, b) => a.k - b.k).map(point => ({
    ...point, gain: point.population - baseline.population,
  }))
})
const max = computed(() => Math.max(1, ...gain.value.map(point => point.gain)))
</script>

<template>
  <div v-if="gain.length" class="gain-chart" aria-label="不同 K 值的累计新增覆盖人口">
    <div class="axis-labels" aria-hidden="true"><span>{{ number.format(max) }}</span><span>{{ number.format(max / 2) }}</span><span>0</span></div>
    <div class="bars">
      <i v-for="tick in [0, 50, 100]" :key="tick" class="gridline" :style="{ bottom: tick + '%' }" aria-hidden="true"></i>
      <div v-for="point in gain" :key="point.k" class="bar-group" :class="{ active: point.k === active }">
        <div class="bar" :style="{ height: (Math.max(0, point.gain) / max * 100) + '%' }"><span>{{ number.format(point.gain) }}</span></div>
        <button v-if="interactive" type="button" :aria-pressed="point.k === active" :disabled="busy"
          :title="`覆盖率 ${point.rate.toFixed(2)}%`" @click="emit('select', point.k)">K={{ point.k }}</button>
        <span v-else class="k-label" :title="`覆盖率 ${point.rate.toFixed(2)}%`">K={{ point.k }}</span>
      </div>
    </div>
  </div>
  <p v-else class="chart-note">缺少 K=0 基线，累计新增人口待核对。</p>
</template>

<style scoped>
.gain-chart { display: grid; grid-template-columns: 55px minmax(0, 1fr); gap: 6px; padding: 23px 6px 32px 0; min-width: 0; font-size: 12px; }
.axis-labels { position: relative; display: flex; flex-direction: column; align-items: flex-end; justify-content: space-between; color: var(--text-muted); margin: -7px 0; }
.bars { position: relative; height: 95px; display: flex; justify-content: space-around; gap: 4px; }
.gridline { position: absolute; left: 0; right: 0; border-top: 1px solid var(--divider); }
.bar-group { position: relative; display: flex; align-items: flex-end; justify-content: center; flex: 1; min-width: 0; }
.bar { position: relative; display: flex; justify-content: center; width: min(68%, 44px); background: #779984; border-radius: 4px 4px 0 0; }
.active .bar { background: var(--action); }
.bar span { position: absolute; bottom: calc(100% + 3px); color: var(--heading); white-space: nowrap; font-variant-numeric: tabular-nums; }
button, .k-label { position: absolute; top: 100%; white-space: nowrap; padding: 3px 5px; margin-top: 3px; border: 0; border-radius: 5px; background: transparent; color: var(--text); }
button[aria-pressed=true] { background: var(--primary-soft); color: var(--action); font-weight: 650; }
.chart-note { color: var(--text-muted); font-size: 13px; }
</style>
