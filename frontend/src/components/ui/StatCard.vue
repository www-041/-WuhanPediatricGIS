<script setup lang="ts">
withDefaults(defineProps<{
  label: string
  value?: string | number | null
  unit?: string
  hint?: string
  dot?: string
  placeholder?: boolean
}>(), { placeholder: false })
</script>

<template>
  <div class="stat-card" :class="{ 'is-placeholder': placeholder }">
    <div class="stat-label">
      <span v-if="dot" class="stat-dot" :style="{ background: dot }" />
      {{ label }}
    </div>
    <div class="stat-value">
      <template v-if="!placeholder && value !== null && value !== undefined && value !== ''">{{ value }}<span v-if="unit" class="unit">{{ unit }}</span></template>
      <template v-else><span class="stat-trend placeholder">待接入</span></template>
    </div>
    <div v-if="hint" class="stat-hint">{{ hint }}</div>
  </div>
</template>
