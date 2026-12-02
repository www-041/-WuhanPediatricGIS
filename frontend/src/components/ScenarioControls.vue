<script setup lang="ts">
import { computed } from 'vue'
import type { ScenarioTime } from '../types/api'

const props = withDefaults(defineProps<{
  time: ScenarioTime
  threshold: number
  k: number
  disabled?: boolean
  busy?: boolean
}>(), { disabled: false, busy: false })

const emit = defineEmits<{
  'update:time': [value: ScenarioTime]
  'update:threshold': [value: number]
  'update:k': [value: number]
  'run-coverage': []
  'run-optimization': []
}>()

const thresholdValid = computed(() => Number.isFinite(props.threshold) && props.threshold >= 1 && props.threshold <= 50_000)
const kValid = computed(() => Number.isInteger(props.k) && props.k >= 0 && props.k <= 1000)
const actionsDisabled = computed(() => props.disabled || props.busy || !thresholdValid.value)
</script>

<template>
  <section class="scenario-controls" aria-labelledby="scenario-title">
    <div class="section-heading">
      <div>
        <p class="eyebrow">分析情景</p>
        <h2 id="scenario-title">服务与参数</h2>
      </div>
      <span class="weekday-chip">工作日</span>
    </div>

    <label class="field-label" for="service-type">服务类型</label>
    <select id="service-type" class="field-control" disabled>
      <option>普通儿科门诊</option>
    </select>
    <p class="field-hint">急诊数据待核验，暂不纳入本情景。</p>

    <label class="field-label" for="scenario-time">服务时段</label>
    <select id="scenario-time" data-testid="time-select" class="field-control" :value="time" @change="emit('update:time', ($event.target as HTMLSelectElement).value as ScenarioTime)">
      <option value="14:00">14:00 · 日间门诊</option>
      <option value="21:00">21:00 · 夜间门诊</option>
    </select>

    <label class="field-label" for="threshold">网络距离阈值</label>
    <div class="input-with-unit">
      <input id="threshold" data-testid="threshold-input" class="field-control" type="number" min="1" max="50000" step="100" :value="threshold" @input="emit('update:threshold', Number(($event.target as HTMLInputElement).value))" />
      <span>米</span>
    </div>
    <p v-if="!thresholdValid" class="field-error">阈值需在 1–50,000 米之间</p>
    <p v-else class="field-hint">使用 GIS 路网距离矩阵，不进行直线距离估算。</p>

    <label class="field-label" for="extension-k">延时候选机构数 K</label>
    <input id="extension-k" data-testid="k-input" class="field-control" type="number" min="0" max="1000" step="1" :value="k" @input="emit('update:k', Number(($event.target as HTMLInputElement).value))" />
    <p v-if="!kValid" class="field-error">K 需为 0–1,000 之间的整数</p>
    <p v-else class="field-hint">优化以工作日 21:00 现状为基线，最多选择 K 家。</p>

    <div id="run-step" class="action-stack" tabindex="-1">
      <button data-testid="run-coverage" class="button-primary" :disabled="actionsDisabled" @click="emit('run-coverage')">
        <span class="button-icon">◉</span>{{ busy ? '正在计算…' : '开始覆盖分析' }}
      </button>
      <button data-testid="run-optimization" class="button-secondary" :disabled="actionsDisabled || !kValid" @click="emit('run-optimization')">
        <span class="button-icon">✣</span>开始资源优化
      </button>
    </div>
    <p v-if="disabled" class="availability-note">当前数据模式不可计算，请先切换到合成演示，或等待正式数据验收。</p>
  </section>
</template>
