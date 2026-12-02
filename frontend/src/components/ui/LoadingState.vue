<script setup lang="ts">
withDefaults(defineProps<{ label?: string }>(), { label: '正在加载…' })
</script>

<template>
  <div class="loading-state" role="status">
    <span class="loading-ring" />
    <span>{{ label }}</span>
  </div>
</template>
