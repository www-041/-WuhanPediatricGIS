<script setup lang="ts">
import { computed, ref } from 'vue'
import type { ScenarioTime } from '../types/api'

const props = defineProps<{ time: ScenarioTime; threshold: number; k: number; disabled?: boolean; busy?: boolean }>()
const emit = defineEmits<{
  'update:time': [value: ScenarioTime]
  'update:threshold': [value: number]
  'update:k': [value: number]
  'run-coverage': []
  'run-optimization': []
}>()
const custom = ref(false)
const thresholdValid = computed(() => Number.isFinite(props.threshold) && props.threshold >= 1 && props.threshold <= 50_000)
const kValid = computed(() => Number.isInteger(props.k) && props.k >= 0 && props.k <= 1000)
const blocked = computed(() => props.disabled || props.busy || !thresholdValid.value)
</script>

<template>
  <section class="scenario-controls" aria-labelledby="scenario-title">
    <header><h2 id="scenario-title">分析参数</h2><small>工作日 · 普通儿科门诊</small></header>
    <div class="scenario-row">
      <span>服务时段</span>
      <div class="segments" role="group" aria-label="服务时段">
        <button v-for="slot in (['14:00', '21:00'] as const)" :key="slot" type="button" :aria-pressed="time === slot" :disabled="busy" @click="emit('update:time', slot)">{{ slot }}</button>
      </div>
    </div>
    <div class="scenario-row">
      <span>路网距离</span>
      <div class="segments" role="group" aria-label="路网距离阈值">
        <button v-for="distance in [3000, 5000]" :key="distance" type="button" :aria-pressed="!custom && threshold === distance" :disabled="busy"
          @click="custom = false; emit('update:threshold', distance)">{{ distance / 1000 }} km</button>
        <button type="button" :aria-expanded="custom" :disabled="busy" @click="custom = !custom">自定义</button>
      </div>
    </div>
    <label v-if="custom" class="custom-field">阈值（米）
      <input data-testid="threshold-input" type="number" min="1" max="50000" :disabled="busy" :value="threshold" @input="emit('update:threshold', Number(($event.target as HTMLInputElement).value))" />
    </label>
    <p v-if="!thresholdValid" class="field-error">阈值需在 1–50,000 米之间</p>
    <button data-testid="run-coverage" class="button-primary" type="button" :disabled="blocked" @click="emit('run-coverage')">{{ busy ? '正在计算…' : '运行覆盖分析' }}</button>
    <p v-if="disabled" class="availability-note">当前数据待通过计算校验。</p>
    <details class="additional-controls">
      <summary>单情景优化</summary>
      <label class="custom-field">延时机构上限 K
        <input data-testid="k-input" type="number" min="0" max="1000" step="1" :disabled="busy" :value="k" @input="emit('update:k', Number(($event.target as HTMLInputElement).value))" />
      </label>
      <p v-if="!kValid" class="field-error">K 需为 0–1,000 之间的整数</p>
      <button data-testid="run-optimization" class="button-secondary" type="button" :disabled="blocked || !kValid" @click="emit('run-optimization')">运行优化</button>
    </details>
  </section>
</template>

<style scoped>
.scenario-controls { display: grid; gap: 10px; }
header { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 4px; }
h2 { margin: 0; font-size: 16px; }
small, summary { color: var(--text-muted); font-size: 12px; }
.scenario-row { display: grid; grid-template-columns: 4.3em minmax(0, 1fr); align-items: center; gap: 6px; font-size: 13px; }
.segments { display: flex; align-items: center; gap: 2px; padding: 2px; border: 1px solid var(--divider); border-radius: 8px; background: var(--surface-soft); }
.segments button { flex: 1; white-space: nowrap; min-height: 30px; padding: 0 5px; border: 0; border-radius: 6px; background: transparent; font-size: 12px; color: var(--text); }
.segments button:is([aria-pressed=true], [aria-expanded=true]) { background: var(--primary); color: var(--action); font-weight: 700; }
.button-primary, .button-secondary { min-height: 36px; }
.custom-field { display: flex; align-items: center; justify-content: space-between; gap: 8px; font-size: 13px; }
.custom-field input { width: 92px; padding: 5px; border: 1px solid var(--divider); border-radius: 6px; }
.additional-controls { color: var(--text); }
.additional-controls summary { cursor: pointer; }
.additional-controls[open] > * + * { margin-top: 8px; }
.availability-note, .field-error { margin: 0; }
</style>
