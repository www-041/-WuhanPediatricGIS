<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { OptimizationTrendPoint } from '../../api/spatialAnalysis'

const props = defineProps<{ points: OptimizationTrendPoint[]; active: number | null; busy: boolean }>()
const emit = defineEmits<{ select: [k: number] }>()
const canvas = ref<HTMLCanvasElement | null>(null)
const format = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 1 })
let observer: ResizeObserver | undefined

function draw() {
  const element = canvas.value
  if (!element) return
  const width = element.clientWidth, height = element.clientHeight
  if (!width || !height) return
  const scale = window.devicePixelRatio || 1
  element.width = Math.round(width * scale)
  element.height = Math.round(height * scale)
  const context = element.getContext('2d')
  if (!context) return
  context.scale(scale, scale)
  const styles = getComputedStyle(element)
  const grid = styles.getPropertyValue('--chart-grid').trim()
  const ink = styles.getPropertyValue('--text-muted').trim()
  const line = styles.getPropertyValue('--chart-line').trim()
  const activePoint = styles.getPropertyValue('--accent-yellow').trim()

  const left = 43, right = width - 16, top = 13, bottom = height - 25
  const maxK = Math.max(1, ...props.points.map(point => point.k))
  const x = (k: number) => left + (right - left) * k / maxK
  const y = (rate: number) => bottom - (bottom - top) * rate / 100
  context.font = '12px system-ui, sans-serif'
  context.strokeStyle = grid
  context.fillStyle = ink
  context.textAlign = 'right'
  context.textBaseline = 'middle'
  for (const tick of [0, 25, 50, 75, 100]) {
    context.fillText(tick + '%', left - 8, y(tick))
    context.beginPath()
    context.moveTo(left, y(tick))
    context.lineTo(right, y(tick))
    context.stroke()
  }
  context.strokeStyle = line
  context.lineWidth = 2.5
  context.beginPath()
  props.points.forEach((point, index) => {
    if (index === 0) context.moveTo(x(point.k), y(point.rate))
    else context.lineTo(x(point.k), y(point.rate))
  })
  context.stroke()

  context.textAlign = 'center'
  const showAllTicks = width >= props.points.length * 42 + 48
  props.points.forEach((point, index) => {
    const active = point.k === props.active
    context.beginPath()
    context.arc(x(point.k), y(point.rate), active ? 6 : 4, 0, 2 * Math.PI)
    context.fillStyle = active ? activePoint : line
    context.fill()
    context.lineWidth = 1.5
    context.stroke()
    if (showAllTicks || index === 0 || index === props.points.length - 1 || active) {
      context.fillStyle = ink
      context.fillText(String(point.k), x(point.k), height - 10)
    }
  })
}

onMounted(() => {
  draw()
  if (canvas.value && typeof ResizeObserver !== 'undefined') {
    observer = new ResizeObserver(draw)
    observer.observe(canvas.value)
  }
})
watch(() => [props.points, props.active], () => { void nextTick(draw) })
onBeforeUnmount(() => observer?.disconnect())
</script>

<template>
  <canvas ref="canvas" aria-hidden="true"></canvas>
  <div class="axis-note">K · 新增机构上限</div>
  <ul aria-label="各 K 值的覆盖率与覆盖人口">
    <li v-for="point in points" :key="point.k">
      <button type="button" :aria-pressed="point.k === active" :disabled="busy" @click="emit('select', point.k)">
        <span>K = {{ point.k }}</span><strong>{{ format.format(point.rate) }}%</strong>
        <small>{{ format.format(point.population) }} 人</small>
      </button>
    </li>
  </ul>
</template>

<style scoped>
canvas { display: block; width: 100%; height: 154px; }
.axis-note { color: var(--text-muted); font-size: 12px; text-align: right; }
ul { display: grid; grid-template-columns: repeat(auto-fit, minmax(92px, 1fr)); gap: 6px; margin: 10px 0 0; padding: 0; list-style: none; }
button { display: grid; width: 100%; gap: 2px; padding: 7px; border: 1px solid var(--divider); border-radius: 10px; background: var(--surface-soft); color: var(--text); text-align: left; }
button[aria-pressed=true] { border-color: var(--focus-ring); background: var(--primary-soft); }
button strong { font-size: 16px; }
button small { font-size: 12px; }
</style>
