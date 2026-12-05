<script setup lang="ts">
import type { ResearchExtents, ResearchLocation } from './researchMap'
defineProps<{ extents: ResearchExtents | null; fallback?: boolean }>()
const emit = defineEmits<{ locate: [location: ResearchLocation] }>()
const options = [
  { id: 'main', label: '武昌区主体' },
  { id: 'enclave', label: '石洞街飞地' },
  { id: 'all', label: '完整研究区' },
] as const
</script>

<template>
  <details v-if="extents?.main || fallback" class="research-location">
    <summary aria-label="地图定位">地图定位</summary>
    <div aria-label="研究区定位范围">
      <button v-for="option in options" :key="option.id" type="button" :disabled="!extents?.[option.id] && !(fallback && option.id === 'all')"
        @click="emit('locate', option.id); ($event.currentTarget as HTMLElement).closest('details')?.removeAttribute('open')">{{ option.label }}</button>
    </div>
  </details>
</template>

<style scoped>
details { position: relative; display: inline-block; color: var(--heading); }
summary { display: grid; min-height: 34px; padding: 0 10px; place-items: center; border: 1px solid var(--divider); border-radius: 7px; background: var(--card); cursor: pointer; list-style: none; font-size: 13px; }
div { position: absolute; z-index: 10; top: calc(100% + 4px); right: 0; display: grid; min-width: 132px; gap: 3px; padding: 5px; border: 1px solid var(--divider); border-radius: 8px; background: var(--card); box-shadow: var(--shadow-sm); }
button { text-align: left; padding: 7px 9px; border: 0; border-radius: 5px; background: var(--card); color: var(--text); white-space: nowrap; }
button:not(:disabled):hover, button:focus-visible { background: var(--primary-soft); }
</style>
