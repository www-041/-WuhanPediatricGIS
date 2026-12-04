<script setup lang="ts">
import { computed, ref } from 'vue'
import { referenceApi } from '../api/reference'
import type { ReferenceStatus } from '../api/reference'
import StatusBadge from '../components/ui/StatusBadge.vue'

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
  featured?: boolean
  span: 4 | 5 | 8
}

const figures: Figure[] = [
  { id: '01', title: '医疗机构空间分布图', category: 'A', categoryLabel: '医疗资源分析', desc: '候选儿科医疗机构按类别与圈层分级符号化，叠加研究区边界与 0–2/2–5 km 缓冲带。', source: '源机构名录 · 高德地理编码 · WGS84', method: '分级符号化 · 圈层统计', owner: '张文煊（医疗供给）', span: 4 },
  { id: '02', title: '昼夜门诊开放机构对比图', category: 'A', categoryLabel: '医疗资源分析', desc: '工作日 14:00 与 21:00 普通儿科门诊开放状态双图对照，区分开放 / 部分工作日 / 临界 / 关闭 / 不适用。', source: 'out14 / out21 判定台账', method: '双图对照 · 分时符号化', owner: '张文煊（医疗供给）', featured: true, span: 8 },
  { id: '03', title: '延时服务候选机构分布图', category: 'A', categoryLabel: '医疗资源分析', desc: '按 A/B 分层展示延时服务候选及其资格说明。', source: 'eligible_extension 判定', method: '候选分层符号化', owner: '张文煊（医疗供给）', span: 4 },
  { id: '04', title: '研究区区位与范围图', category: 'B', categoryLabel: '儿童人口分析', desc: '武昌区及周边研究区范围、行政边界与区位示意，标注圈层与飞地口径。', source: '以交付版本的边界清单为准', method: '边界制图 · 区位标注', owner: '待登记（儿童人口组）', span: 4 },
  { id: '05', title: '儿童人口分布图', category: 'B', categoryLabel: '儿童人口分析', desc: '0–14 岁儿童人口栅格按像元分级着色，展示需求空间分布。', source: 'WorldPop 分年龄栅格', method: '栅格分级着色', owner: '待登记（儿童人口组）', span: 4 },
  { id: '06', title: '医疗资源与儿童人口供需叠加图', category: 'B', categoryLabel: '儿童人口分析', desc: '医疗机构点位与儿童人口需求叠加，呈现供需空间匹配概貌。', source: '机构点 + 人口栅格', method: '多源叠加分析', owner: '待登记（儿童人口组）', span: 4 },
  { id: '07', title: '机动车道路网络分布图', category: 'C', categoryLabel: '道路网络分析', desc: '武汉研究区及外围机动车道路网络，含桥梁、隧道与通行道路筛选。', source: 'Geofabrik / OSM 道路', method: '道路筛选 · 网络制图', owner: '待登记（道路网络组）', span: 4 },
  { id: '08', title: '医疗最短道路路径分析示例图', category: 'C', categoryLabel: '道路网络分析', desc: '抽样需求点到机构的最短道路路径示例，验证网络拓扑与距离计算。', source: 'MapGIS 网络分析', method: '最短路径分析', owner: '待登记（道路网络组）', span: 4 },
  { id: '09', title: '昼夜儿科医疗可达性对比图', category: 'D', categoryLabel: '综合空间分析', desc: '14:00 与 21:00 人口加权覆盖对比，展示夜间服务收缩与覆盖缺口。', source: '覆盖计算 + OD 矩阵', method: '人口加权覆盖评价', owner: '白佳琪（综合空间分析）', featured: true, span: 8 },
  { id: '10', title: '夜间医疗服务不足区域图', category: 'D', categoryLabel: '综合空间分析', desc: '21:00 仍未覆盖的儿童人口集中区域及缺口区域分组。', source: '覆盖计算 · 邻接分组', method: '缺口区域识别', owner: '白佳琪（综合空间分析）', span: 4 },
  { id: '11', title: 'MCLP 优化前后对比图', category: 'D', categoryLabel: '综合空间分析', desc: 'K 家延时机构优化前后覆盖变化，区分原有覆盖 / 新增覆盖 / 仍未覆盖。', source: 'MCLP 优化模型输出', method: '优化前后对比', owner: '白佳琪（综合空间分析）', featured: true, span: 8 },
]

const categories = [
  { key: 'all', label: '全部成果' },
  { key: 'A', label: 'A · 医疗资源分析' },
  { key: 'B', label: 'B · 儿童人口分析' },
  { key: 'C', label: 'C · 道路网络分析' },
  { key: 'D', label: 'D · 综合空间分析' },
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
const previewAsset = computed(() => preview.value && deliveredFigures.value.get(preview.value.id))

const filtered = computed(() =>
  activeCategory.value === 'all' ? figures : figures.filter(f => f.category === activeCategory.value),
)
</script>

<template>
  <div class="gallery-page">
    <section class="gallery-hero">
      <p class="hero-kicker">Research Gallery</p>
      <h1>研究成果</h1>
      <p class="hero-desc">浏览医疗资源、儿童人口、道路网络与综合空间分析专题图。</p>
      <div class="gallery-filter" role="tablist" aria-label="成果分类筛选">
        <button
          v-for="cat in categories" :key="cat.key" type="button" role="tab"
          :aria-selected="activeCategory === cat.key"
          :class="{ active: activeCategory === cat.key }"
          @click="activeCategory = cat.key"
        >{{ cat.label }}</button>
      </div>
      <p class="gallery-count">共 <strong>{{ filtered.length }}</strong> 个图件条目 · {{ filtered.filter(figure => deliveredFigures.has(figure.id)).length }} 张可预览</p>
      <p v-if="reference?.dataset_version" class="gallery-count">参考数据版本 {{ reference.dataset_version }}</p>
    </section>

    <div class="bento-grid">
      <article
        v-for="figure in filtered" :key="figure.id"
        class="figure-card" :class="[`col-${figure.span}`, { featured: figure.featured }]"
      >
        <button class="figure-thumb" type="button" @click="preview = figure" :aria-label="`预览图${figure.id} ${figure.title}`">
          <span class="thumb-watermark">图 {{ figure.id }}</span>
          <img v-if="deliveredFigures.has(figure.id)" class="figure-image" :src="deliveredFigures.get(figure.id)?.url" :alt="figure.title" loading="lazy" />
          <span v-else class="thumb-placeholder">
            <i>▦</i>
            <em>图件待接入</em>
          </span>
        </button>
        <div class="figure-body">
          <div class="figure-heading">
            <span class="figure-badge">{{ figure.categoryLabel }}</span>
            <StatusBadge variant="pending" :label="deliveredFigures.has(figure.id) ? '参考图件 · 待验收' : '待接入'" />
          </div>
          <h3 class="figure-title">{{ figure.id }} · {{ figure.title }}</h3>
          <p class="figure-desc">{{ description(figure) }}</p>
          <dl class="figure-meta">
            <div><dt>数据来源</dt><dd>{{ deliveredFigures.get(figure.id)?.source ?? figure.source }}</dd></div>
            <div><dt>制图方法</dt><dd>{{ figure.method }}</dd></div>
            <div><dt>负责人</dt><dd>{{ deliveredFigures.get(figure.id)?.owner ?? figure.owner }}</dd></div>
          </dl>
          <div class="figure-actions">
            <button class="btn btn-secondary btn-sm" type="button" @click="preview = figure">查看大图</button>
            <a v-if="deliveredFigures.has(figure.id)" class="btn btn-ghost btn-sm" :href="deliveredFigures.get(figure.id)?.url" :download="`图${figure.id}_${figure.title}.png`">PNG 下载</a>
            <button v-else class="btn btn-ghost btn-sm" type="button" disabled title="PNG 尚未交付">PNG 下载</button>
            <button class="btn btn-ghost btn-sm" type="button" disabled title="PDF 尚未交付">PDF 下载</button>
          </div>
        </div>
      </article>
    </div>

    <!-- 大图预览 -->
    <div v-if="preview" class="preview-overlay" role="dialog" aria-modal="true" :aria-label="`${preview.id} ${preview.title}`" @click.self="preview = null">
      <div class="preview-dialog">
        <header class="preview-head">
          <div>
            <span class="figure-badge">{{ preview.categoryLabel }}</span>
            <h2>{{ preview.id }} · {{ preview.title }}</h2>
          </div>
          <button class="preview-close" type="button" aria-label="关闭预览" @click="preview = null">×</button>
        </header>
        <div class="preview-stage">
          <img v-if="previewAsset" class="figure-image" :src="previewAsset.url" :alt="preview.title" />
          <span v-else class="thumb-placeholder"><i>▦</i><em>图件待接入</em></span>
        </div>
        <footer class="preview-foot">
          <p>{{ description(preview) }}</p>
          <p v-if="previewAsset?.notes">{{ previewAsset.notes }}</p>
          <p class="preview-meta">{{ previewAsset?.source ?? preview.source }} · {{ preview.method }} · {{ previewAsset?.owner ?? preview.owner }}</p>
          <div class="figure-actions">
            <a v-if="previewAsset" class="btn btn-secondary btn-sm" :href="previewAsset.url" :download="`图${preview.id}_${preview.title}.png`">下载 PNG</a>
            <button v-else class="btn btn-secondary btn-sm" type="button" disabled>下载 PNG</button>
            <button class="btn btn-secondary btn-sm" type="button" disabled>下载 PDF</button>
          </div>
        </footer>
      </div>
    </div>
  </div>
</template>

<style scoped>
.gallery-page { max-width: 1480px; margin: 0 auto; padding: 26px 28px 40px; }
.gallery-hero { margin: 8px 2px 24px; }
.hero-kicker { margin: 0 0 8px; color: var(--kicker); font-size: 12px; font-weight: 700; letter-spacing: .04em; }
.gallery-hero h1 { margin: 0 0 10px; color: var(--heading); font-size: 34px; font-weight: 700; letter-spacing: -.02em; }
.hero-desc { max-width: 820px; margin: 0; color: var(--text-muted); font-size: 14px; line-height: 1.75; }
.gallery-filter { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 18px; }
.gallery-filter button { padding: 8px 15px; border: 1px solid var(--divider); border-radius: 999px; color: var(--text); background: var(--card); font-size: 12px; font-weight: 600; transition: all .15s ease; }
.gallery-filter button.active { color: var(--on-accent); border-color: var(--primary); background: var(--primary); box-shadow: var(--shadow-primary); }
.gallery-count { margin: 14px 0 0; color: var(--text-muted); font-size: 12px; }
.gallery-count strong { color: var(--heading); }

.figure-card { display: flex; flex-direction: column; overflow: hidden; border: 1px solid var(--card-border); border-radius: var(--radius-lg); background: var(--card); box-shadow: var(--shadow-sm); transition: transform .18s ease, box-shadow .18s ease; }
.figure-card:hover { transform: translateY(-2px); box-shadow: var(--shadow-md); }
.figure-thumb { position: relative; display: block; width: 100%; height: 220px; padding: 0; border: 0; cursor: pointer; background: var(--surface-soft); }
.figure-card.featured .figure-thumb { height: 280px; }
.figure-image { display: block; width: 100%; height: 100%; min-height: 0; object-fit: contain; }
.thumb-watermark { position: absolute; z-index: 2; top: 12px; left: 12px; padding: 4px 9px; border-radius: 7px; color: #fff; background: var(--action); font-size: 10px; font-weight: 700; letter-spacing: .04em; }
.thumb-placeholder { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 10px; color: var(--text-muted); }
.thumb-placeholder i { font-size: 34px; font-style: normal; }
.thumb-placeholder em { font-size: 11px; font-style: normal; letter-spacing: .04em; }

.figure-body { display: flex; flex: 1; flex-direction: column; gap: 10px; padding: 16px 18px 18px; }
.figure-heading { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.figure-badge { padding: 4px 9px; border-radius: 7px; color: var(--on-accent); background: var(--primary-soft); font-size: 10px; font-weight: 700; }
.figure-title { margin: 0; color: var(--heading); font-size: 15px; font-weight: 700; letter-spacing: -.01em; }
.figure-desc { margin: 0; color: var(--text-muted); font-size: 12px; line-height: 1.65; }
.figure-meta { display: grid; gap: 5px; margin: 4px 0 0; }
.figure-meta div { display: flex; gap: 8px; font-size: 11px; line-height: 1.5; }
.figure-meta dt { flex: 0 0 56px; color: var(--text-muted); }
.figure-meta dd { margin: 0; color: var(--text); }
.figure-actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: auto; padding-top: 12px; }
.figure-actions a { text-decoration: none; }

.preview-overlay { position: fixed; inset: 0; z-index: 100; display: grid; padding: 30px; place-items: center; background: rgba(39, 36, 31, .55); backdrop-filter: blur(4px); }
.preview-dialog { width: min(920px, 100%); min-width: 0; max-height: 90vh; overflow: auto; border-radius: var(--radius-xl); background: var(--card); box-shadow: var(--shadow-lg); }
.preview-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; padding: 20px 24px; border-bottom: 1px solid var(--divider); }
.preview-head h2 { margin: 8px 0 0; color: var(--heading); font-size: 19px; }
.preview-close { border: 0; color: var(--text-muted); background: transparent; font-size: 26px; line-height: 1; cursor: pointer; }
.preview-stage { position: relative; display: grid; height: 420px; place-items: center; background: var(--surface-soft); }
.preview-foot { padding: 18px 24px 22px; }
.preview-foot p { margin: 0 0 6px; color: var(--text-muted); font-size: 12px; line-height: 1.65; }
.preview-meta { font-size: 11px !important; color: var(--text-muted) !important; }
</style>
