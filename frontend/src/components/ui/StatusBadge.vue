<script setup lang="ts">
import { computed } from 'vue'

/**
 * 数据状态标签。variant 对应业务语义：
 *  accepted  = 正式数据已验收
 *  pending   = 正式数据待验收 / 待接入
 *  synthetic = 合成测试数据
 *  failed    = 数据加载失败
 *  unknown   = 未知
 */
const props = defineProps<{
  variant?: 'accepted' | 'pending' | 'synthetic' | 'failed' | 'unknown'
  label?: string
}>()

const text = computed(() => {
  if (props.label) return props.label
  switch (props.variant) {
    case 'accepted': return '已验收'
    case 'pending': return '待验收'
    case 'synthetic': return '合成测试'
    case 'failed': return '加载失败'
    default: return '未知'
  }
})
</script>

<template>
  <span class="status-badge" :class="variant ?? 'unknown'">{{ text }}</span>
</template>
