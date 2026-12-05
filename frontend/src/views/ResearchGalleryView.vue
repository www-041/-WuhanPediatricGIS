<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { referenceApi } from '../api/reference'
import type { ReferenceStatus } from '../api/reference'

const props = defineProps<{ reference?: ReferenceStatus | null }>()

interface Figure {
  id: string
  title: string
  category: 'A' | 'B' | 'C' | 'D'
  categoryLabel: string
  desc: string
  source: string
  method: string
  owner: string
}

const figures: Figure[] = [
  { id: '01', title: '医疗机构空间分布图', category: 'A', categoryLabel: '医疗资源分析', desc: '候选儿科医疗机构按类别与圈层分级符号化，叠加研究区边界与 0–2/2–5 km 缓冲带。', source: '源机构名录 · 高德地理编码 · WGS84', method: '分级符号化 · 圈层统计', owner: '张文煊（医疗供给）' },
  { id: '02', title: '昼夜门诊开放机构对比图', category: 'A', categoryLabel: '医疗资源分析', desc: '工作日 14:00 与 21:00 普通儿科门诊开放状态双图对照，区分开放 / 部分工作日 / 临界 / 关闭 / 不适用。', source: 'out14 / out21 判定台账', method: '双图对照 · 分时符号化', owner: '张文煊（医疗供给）' },
  { id: '03', title: '延时服务候选机构分布图', category: 'A', categoryLabel: '医疗资源分析', desc: '按 A/B 分层展示延时服务候选及其资格说明。', source: 'eligible_extension 判定', method: '候选分层符号化', owner: '张文煊（医疗供给）' },
  { id: '04', title: '研究区区位与范围图', category: 'B', categoryLabel: '儿童人口分析', desc: '武昌区及周边研究区范围、行政边界与区位示意，标注圈层与飞地口径。', source: '以交付版本的边界清单为准', method: '边界制图 · 区位标注', owner: '待登记（儿童人口组）' },
  { id: '05', title: '儿童人口分布图', category: 'B', categoryLabel: '儿童人口分析', desc: '0–14 岁儿童人口栅格按像元分级着色，展示需求空间分布。', source: 'WorldPop 分年龄栅格', method: '栅格分级着色', owner: '待登记（儿童人口组）' },
  { id: '06', title: '医疗资源与儿童人口供需叠加图', category: 'B', categoryLabel: '儿童人口分析', desc: '医疗机构点位与儿童人口需求叠加，呈现供需空间匹配概貌。', source: '机构点 + 人口栅格', method: '多源叠加分析', owner: '待登记（儿童人口组）' },
  { id: '07', title: '机动车道路网络分布图', category: 'C', categoryLabel: '道路网络分析', desc: '武汉研究区及外围机动车道路网络，含桥梁、隧道与通行道路筛选。', source: 'Geofabrik / OSM 道路', method: '道路筛选 · 网络制图', owner: '待登记（道路网络组）' },
  { id: '08', title: '医疗最短道路路径分析示例图', category: 'C', categoryLabel: '道路网络分析', desc: '抽样需求点到机构的最短道路路径示例，验证网络拓扑与距离计算。', source: 'MapGIS 网络分析', method: '最短路径分析', owner: '待登记（道路网络组）' },
  { id: '09', title: '昼夜儿科医疗可达性对比图', category: 'D', categoryLabel: '综合空间分析', desc: '14:00 与 21:00 人口加权覆盖对比，展示夜间服务收缩与覆盖缺口。', source: '覆盖计算 + OD 矩阵', method: '人口加权覆盖评价', owner: '白佳琪（综合空间分析）' },
  { id: '10', title: '夜间医疗服务不足区域图', category: 'D', categoryLabel: '综合空间分析', desc: '21:00 仍未覆盖的儿童人口集中区域及缺口区域分组。', source: '覆盖计算 · 邻接分组', method: '缺口区域识别', owner: '白佳琪（综合空间分析）' },
  { id: '11', title: 'MCLP 优化前后对比图', category: 'D', categoryLabel: '综合空间分析', desc: 'K 家延时机构优化前后覆盖变化，区分原有覆盖 / 新增覆盖 / 仍未覆盖。', source: 'MCLP 优化模型输出', method: '优化前后对比', owner: '白佳琪（综合空间分析）' },
]

const categories = [
  { key: 'all', label: '全部' },
  { key: 'A', label: '医疗资源' },
  { key: 'B', label: '儿童人口' },
  { key: 'C', label: '道路网络' },
  { key: 'D', label: '综合分析' },
] as const
type CategoryKey = (typeof categories)[number]['key']

const reference = computed(() => props.reference?.state === 'ready'
  && props.reference.data_label === 'REAL_REFERENCE_ONLY' ? props.reference : null)
const figureCatalog = computed(() => props.reference?.data_label === 'REAL_REFERENCE_ONLY'
  && (props.reference.state === 'ready' || props.reference.state === 'partial') ? props.reference : null)
const deliveredFigures = computed(() => new Map(
  (figureCatalog.value?.maps ?? [])
    .filter(figure => figure.dataset_version === figureCatalog.value?.dataset_version)
    .map(figure => [figure.map_id, { ...figure, url: referenceApi.figureUrl(figure.map_id) }])
))

const imageStates = ref<Record<string, 'ready' | 'error'>>({})
const retries = ref<Record<string, number>>({})
watch(figureCatalog, () => { imageStates.value = {}; retries.value = {} })
function thumbnailUrl(id: string) {
  const url = deliveredFigures.value.get(id)?.url
  return url && `${url}?v=${encodeURIComponent(figureCatalog.value?.dataset_version ?? '')}&retry=${retries.value[id] ?? 0}`
}
function retryThumbnail(id: string) {
  delete imageStates.value[id]
  retries.value[id] = (retries.value[id] ?? 0) + 1
}

function description(figure: Figure) {
  const deliveredDescription = deliveredFigures.value.get(figure.id)?.description
  if (deliveredDescription) return deliveredDescription
  const stats = reference.value?.facility_statistics
  const facilities = reference.value?.counts.facilities
  if (figure.id === '01' && typeof facilities === 'number') return `参考图层含 ${facilities} 家机构。${figure.desc}`
  if (figure.id === '02' && stats) return `来源门诊记录中 14:00 开放 ${stats.out14} 家，21:00 开放 ${stats.out21} 家。${figure.desc}`
  if (figure.id === '03' && stats) return `来源供给表登记 ${stats.extension_candidates} 家候选。${figure.desc}`
  return figure.desc
}

const activeCategory = ref<CategoryKey>('all')
const preview = ref<Figure | null>(null)
const dialog = ref<HTMLDialogElement | null>(null)
const zoom = ref(1)
const distance = ref(3)
const previewState = ref<'loading' | 'ready' | 'error'>('loading')
const previewRetry = ref(0)
const previewAsset = computed(() => preview.value && deliveredFigures.value.get(preview.value.id))
const integrated = computed(() => new Set(figureCatalog.value?.integrated_assets))
const filtered = computed(() =>
  activeCategory.value === 'all' ? figures : figures.filter(f => f.category === activeCategory.value),
)
const registered = computed(() => filtered.value.filter(figure => deliveredFigures.value.has(figure.id)))
const previewable = computed(() => registered.value.filter(figure => imageStates.value[figure.id] === 'ready').length)
const index = computed(() => registered.value.findIndex(figure => figure.id === preview.value?.id))
function variant(figure: Figure, km: number, extension: 'png' | 'pdf') {
  const file = `figure_${figure.id}_${km}km${figure.id === '11' ? '_k1' : ''}.${extension}`
  return integrated.value.has(file) ? { file, url: referenceApi.figureAssetUrl(file) } : null
}
const variantAvailable = computed(() => preview.value && variant(preview.value, 5, 'png'))
const previewPng = computed(() => {
  const figure = preview.value
  if (!figure) return null
  return variant(figure, distance.value, 'png') ??
    (previewAsset.value ? { url: previewAsset.value.url, file: `图${figure.id}_${figure.title}.png` } : null)
})
const previewPdf = computed(() => preview.value && variant(preview.value, distance.value, 'pdf'))
watch(previewPng, () => { previewState.value = 'loading'; previewRetry.value = 0; zoom.value = 1 })
watch(figureCatalog, () => dialog.value?.close())

async function open(figure: Figure) {
  if (!deliveredFigures.value.has(figure.id)) return
  preview.value = figure
  distance.value = 3
  zoom.value = 1
  await nextTick()
  if (!dialog.value?.open) dialog.value?.showModal()
}
function move(step: number) {
  const item = registered.value[index.value + step]
  if (item) void open(item)
}
function changeZoom(delta: number) { zoom.value = Math.min(3, Math.max(1, zoom.value + delta)) }
function retryPreview() { previewRetry.value++; previewState.value = 'loading' }
</script>

<template>
  <div class="gallery-page">
    <div class="gallery-toolbar">
      <div class="gallery-filter" role="group" aria-label="成果分类">
        <button v-for="cat in categories" :key="cat.key" type="button" :aria-pressed="activeCategory === cat.key" @click="activeCategory = cat.key">{{ cat.label }}</button>
      </div>
      <p class="gallery-count" role="status">共 {{ filtered.length }} 个图件 · {{ previewable }} 张可预览</p>
    </div>
    <div class="figure-grid">
      <article v-for="figure in filtered" :key="figure.id" class="figure-card">
        <button class="figure-thumb" type="button" :disabled="!deliveredFigures.has(figure.id)"
          :aria-label="`预览图${figure.id} ${figure.title}`"
          @click="imageStates[figure.id] === 'error' ? retryThumbnail(figure.id) : open(figure)">
          <span class="thumb-watermark">图 {{ figure.id }}</span>
          <img v-if="deliveredFigures.has(figure.id) && imageStates[figure.id] !== 'error'"
            :class="{ 'image-loading': imageStates[figure.id] !== 'ready' }"
            :key="thumbnailUrl(figure.id)" :src="thumbnailUrl(figure.id)" :alt="figure.title"
            @load="imageStates[figure.id] = 'ready'" @error="imageStates[figure.id] = 'error'" />
          <span v-if="imageStates[figure.id] !== 'ready'" class="thumb-status">
            {{ !deliveredFigures.has(figure.id) ? '图件待接入' : imageStates[figure.id] === 'error' ? '图片加载失败 · 点击重试' : '正在加载图片…' }}
          </span>
        </button>
        <div class="figure-body">
          <div class="figure-label">{{ figure.categoryLabel }}<span v-if="deliveredFigures.has(figure.id)">参考图件</span></div>
          <h2>{{ figure.title }}</h2>
          <div v-if="deliveredFigures.has(figure.id)" class="figure-actions">
            <button class="button-secondary" type="button" @click="open(figure)">查看大图</button>
            <a class="download-link" :href="deliveredFigures.get(figure.id)?.url" :download="`图${figure.id}_${figure.title}.png`">下载 PNG</a>
          </div>
        </div>
      </article>
    </div>

    <dialog ref="dialog" class="preview-dialog" aria-labelledby="figure-preview-title"
      @close="preview = null" @keydown.left.prevent="move(-1)" @keydown.right.prevent="move(1)">
      <template v-if="preview">
        <header>
          <h2 id="figure-preview-title">图 {{ preview.id }} · {{ preview.title }}</h2>
          <form method="dialog"><button class="button-secondary" aria-label="关闭预览">关闭</button></form>
        </header>
        <div class="preview-controls">
          <button type="button" :disabled="index <= 0" @click="move(-1)">上一张</button>
          <button type="button" :disabled="index >= registered.length - 1" @click="move(1)">下一张</button>
          <button type="button" :disabled="zoom <= 1" @click="changeZoom(-.25)">缩小</button>
          <button type="button" :disabled="zoom >= 3" @click="changeZoom(.25)">放大</button>
          <button type="button" @click="zoom = 1">适应窗口</button>
          <template v-if="variantAvailable">
            <button v-for="km in [3, 5]" :key="km" type="button" :aria-pressed="distance === km" @click="distance = km">{{ km }} km</button>
          </template>
        </div>
        <div class="preview-stage">
          <img v-if="previewPng && previewState !== 'error'" :key="previewPng.url + previewRetry" :alt="preview.title"
            :src="previewPng.url + '?retry=' + previewRetry"
            :style="{ width: zoom * 100 + '%', height: zoom * 100 + '%' }"
            @load="previewState = 'ready'" @error="previewState = 'error'" />
          <button v-if="previewState === 'error'" class="button-secondary" type="button" @click="retryPreview">原图加载失败 · 重试</button>
          <span v-else-if="previewState === 'loading'" class="preview-status" role="status">正在加载原图…</span>
        </div>
        <footer>
          <details>
            <summary>图件详情</summary>
            <p>{{ description(preview) }}</p>
            <p v-if="previewAsset?.notes">{{ previewAsset.notes }}</p>
            <p>{{ previewAsset?.source ?? preview.source }} · {{ preview.method }} · {{ previewAsset?.owner ?? preview.owner }}</p>
            <p>参考图件 · {{ previewAsset?.dataset_version }}</p>
          </details>
          <div class="figure-actions">
            <a v-if="previewPng" class="download-link" :href="previewPng.url" :download="previewPng.file">下载 PNG</a>
            <a v-if="previewPdf" class="download-link" :href="previewPdf.url" :download="previewPdf.file">下载 PDF</a>
          </div>
        </footer>
      </template>
    </dialog>
  </div>
</template>

<style scoped>
.gallery-page { padding: 16px 20px 24px; }
.gallery-toolbar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 14px; }
.gallery-filter, .figure-actions, .preview-controls { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.gallery-filter button, .preview-controls button { min-height: 36px; padding: 0 10px; border: 1px solid var(--divider); border-radius: 8px; color: var(--text); background: var(--card); }
button[aria-pressed=true] { background: var(--primary); color: var(--action); font-weight: 650; }
.gallery-count { margin: 0; color: var(--text-muted); font-size: 13px; }
.figure-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; }
.figure-card { display: flex; flex-direction: column; gap: 0; min-width: 0; overflow: hidden; border: 1px solid var(--divider); border-radius: 10px; background: var(--card); }
.figure-thumb { position: relative; display: block; width: 100%; aspect-ratio: 16 / 10; padding: 10px; border: 0; border-bottom: 1px solid var(--divider); background: var(--surface-soft); }
.figure-thumb img { position: absolute; inset: 10px; display: block; width: calc(100% - 20px); height: calc(100% - 20px); object-fit: contain; }
.image-loading { opacity: 0; }
.thumb-status { position: absolute; inset: 40% 10px auto; color: var(--text-muted); font-size: 13px; }
.thumb-watermark { position: absolute; top: 8px; left: 8px; z-index: 1; padding: 3px 6px; border-radius: 4px; border: 1px solid var(--divider); background: var(--card); color: var(--text); font-size: 12px; }
.figure-body { display: flex; flex: 1; flex-direction: column; gap: 8px; padding: 12px; }
.figure-body h2 { flex: 1; margin: 0; font-size: 15px; }
.figure-label { display: flex; justify-content: space-between; gap: 5px; color: var(--text-muted); font-size: 12px; }
.figure-actions .button-secondary, .download-link { min-height: 34px; padding: 0 9px; font-size: 13px; }
.download-link { display: inline-flex; align-items: center; border: 1px solid var(--divider); border-radius: 8px; color: var(--action); text-decoration: none; }
.download-link:hover { background: var(--primary-soft); }
.preview-dialog { width: min(1180px, 92vw); max-height: 92vh; padding: 0; border: 1px solid var(--divider); border-radius: 12px; color: var(--text); background: var(--card); }
.preview-dialog::backdrop { background: rgb(20 33 25 / 62%); }
.preview-dialog header, .preview-dialog footer { display: flex; justify-content: space-between; gap: 12px; padding: 12px 16px; }
.preview-dialog h2 { margin: 0; font-size: 18px; }
.preview-dialog footer details { flex: 1; font-size: 13px; }.preview-controls { padding: 0 16px 10px; }.preview-controls button { min-height: 31px; }
.preview-stage { position: relative; height: min(60vh, 640px); padding: 8px; overflow: auto; background: var(--surface-soft); }
.preview-stage img { display: block; object-fit: contain; }.preview-stage button { margin: 12px; }.preview-status { position: absolute; top: 12px; left: 16px; }
@media (max-width: 1060px) { .figure-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
</style>
