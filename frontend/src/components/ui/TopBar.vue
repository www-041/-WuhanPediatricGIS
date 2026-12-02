<script setup lang="ts">
import { computed } from 'vue'
import type { DataMode } from '../../types/api'
import StatusBadge from './StatusBadge.vue'

const props = defineProps<{
  title: string
  breadcrumb: string[]
  mode: DataMode
  state: 'ready' | 'pending' | 'invalid'
  dataLabel: string
  version?: string
  referenceVersion?: string
  statusBusy?: boolean
}>()
const emit = defineEmits<{ 'update:mode': [value: DataMode] }>()

const stateMeta = computed(() => {
  switch (props.state) {
    case 'ready': return { variant: 'accepted' as const, label: '数据已就绪' }
    case 'pending': return { variant: 'pending' as const, label: props.referenceVersion ? '参考图层已接入 · 正式待验收' : '正式数据待验收' }
    case 'invalid': return { variant: 'failed' as const, label: '数据加载失败' }
    default: return { variant: 'unknown' as const, label: '未知状态' }
  }
})
const versionText = computed(() =>
  props.mode === 'synthetic_demo'
    ? '测试夹具 · M1'
    : props.state === 'ready'
      ? props.version ?? '已验收'
      : props.referenceVersion ?? '待接入',
)
</script>

<template>
  <header class="app-topbar">
    <div class="topbar-title">
      <nav class="breadcrumb" aria-label="面包屑">
        <span>工作台</span><i>›</i><span>{{ breadcrumb.join(' · ') }}</span>
      </nav>
      <h1>{{ title }}</h1>
    </div>

    <div class="topbar-actions">
      <div class="topbar-meta">
        <span class="topbar-meta-label">数据版本</span>
        <strong>{{ versionText }}</strong>
      </div>
      <StatusBadge v-if="mode === 'synthetic_demo'" variant="synthetic" label="SYNTHETIC_TEST_ONLY" />
      <StatusBadge v-else :variant="stateMeta.variant" :label="stateMeta.label" />

      <div class="mode-control">
        <label for="data-mode">数据模式</label>
        <select id="data-mode" :value="mode" :disabled="statusBusy" aria-label="选择数据模式" @change="emit('update:mode', ($event.target as HTMLSelectElement).value as DataMode)">
          <option value="real_validated">真实数据</option>
          <option value="synthetic_demo">合成演示</option>
        </select>
      </div>
    </div>
  </header>
</template>

<style scoped>
.app-topbar {
  position: sticky;
  top: 0;
  z-index: 30;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  min-height: 68px;
  padding: 0 26px;
  border-bottom: 1px solid var(--divider);
  background: var(--card);
  backdrop-filter: blur(14px);
}
.topbar-title h1 { margin: 3px 0 0; color: var(--heading); font-size: 19px; font-weight: 700; letter-spacing: -.01em; }
.breadcrumb { display: flex; align-items: center; gap: 7px; color: var(--text-muted); font-size: 11px; }
.breadcrumb i { color: var(--text-muted); font-style: normal; }

.topbar-actions { display: flex; align-items: center; gap: 12px; }
.topbar-meta { display: flex; flex-direction: column; gap: 2px; padding-right: 12px; border-right: 1px solid var(--divider); }
.topbar-meta-label { color: var(--text-muted); font-size: 11px; }
.topbar-meta strong { color: var(--text); font-size: 12px; font-weight: 650; }

.mode-control { display: flex; align-items: center; gap: 8px; padding: 6px 10px; border: 1px solid var(--divider); border-radius: 10px; background: var(--surface-soft); }
.mode-control label { color: var(--text-muted); font-size: 11px; white-space: nowrap; }
.mode-control select { border: 0; outline: 0; color: var(--heading); background: transparent; font-size: 12px; font-weight: 600; }

@media (max-width: 980px) {
  .app-topbar { padding: 0 16px; }
  .topbar-meta { display: none; }
}
@media (max-width: 640px) {
  .app-topbar { flex-wrap: wrap; gap: 10px; padding: 12px 14px; }
  .topbar-actions { width: 100%; justify-content: space-between; }
}
</style>
