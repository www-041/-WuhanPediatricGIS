<script setup lang="ts">
import { computed } from 'vue'
import type { DataMode } from '../../types/api'
import StatusBadge from './StatusBadge.vue'

const props = defineProps<{
  title: string
  mode: DataMode
  state: 'ready' | 'pending' | 'invalid'
  referenceVersion?: string
  statusBusy?: boolean
}>()
const emit = defineEmits<{ 'update:mode': [value: DataMode]; details: [] }>()

const status = computed(() => {
  if (props.statusBusy) return { variant: 'unknown' as const, label: '正在校验数据' }
  if (props.state === 'invalid') return { variant: 'failed' as const, label: '数据加载失败' }
  if (props.mode === 'synthetic_demo') return { variant: 'synthetic' as const, label: 'SYNTHETIC_TEST_ONLY' }
  if (props.state === 'ready') return { variant: 'accepted' as const, label: '数据已就绪' }
  return { variant: 'pending' as const, label: props.referenceVersion ? '参考图层 · 正式待验收' : '正式数据待验收' }
})
</script>

<template>
  <header class="app-topbar">
    <h1>{{ title }}</h1>
    <div class="topbar-actions">
      <button type="button" class="status-button" aria-label="查看数据与方法" @click="emit('details')">
        <StatusBadge :variant="status.variant" :label="status.label" />
      </button>
      <label for="data-mode">数据模式</label>
      <select id="data-mode" :value="mode" :disabled="statusBusy" aria-label="选择数据模式"
        @change="emit('update:mode', ($event.target as HTMLSelectElement).value as DataMode)">
        <option value="real_validated">真实数据</option>
        <option value="synthetic_demo">合成演示</option>
      </select>
    </div>
  </header>
</template>

<style scoped>
.app-topbar { position: sticky; top: 0; z-index: 30; display: flex; align-items: center; justify-content: space-between; gap: 16px; min-height: 62px; padding: 0 20px; border-bottom: 1px solid var(--divider); background: var(--card); }
h1 { margin: 0; color: var(--heading); font-size: 23px; font-weight: 700; }
.topbar-actions { display: flex; align-items: center; gap: 12px; }
.status-button { padding: 4px; border: 0; border-radius: 8px; background: transparent; }
.status-button:hover { background: var(--surface-soft); }
label { color: var(--text-muted); font-size: 13px; }
select { min-height: 36px; padding: 0 8px; border: 1px solid var(--divider); border-radius: 8px; background: var(--card); color: var(--heading); }
</style>
