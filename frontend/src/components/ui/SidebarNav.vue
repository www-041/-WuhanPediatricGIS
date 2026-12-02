<script setup lang="ts">
import type { NavItem, PageId } from '../../types/nav'

const props = defineProps<{
  active: PageId
  statusVariant?: 'accepted' | 'pending' | 'synthetic' | 'failed' | 'unknown'
  statusLabel?: string
}>()
const emit = defineEmits<{ navigate: [page: PageId] }>()

interface Item extends NavItem { icon: string }
const items: Item[] = [
  { id: 'overview', label: '研究概览', en: 'Overview', icon: '<rect x="3.5" y="3.5" width="7" height="7" rx="1.8"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.8"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.8"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.8"/>' },
  { id: 'spatial', label: '空间可达性分析', en: 'Spatial', icon: '<path d="M12 21s-7-5.2-7-11a7 7 0 0 1 14 0c0 5.8-7 11-7 11z"/><circle cx="12" cy="10" r="2.6"/>' },
  { id: 'optimization', label: '资源配置优化', en: 'Optimization', icon: '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="4"/><circle cx="12" cy="12" r="1.1" fill="currentColor" stroke="none"/>' },
  { id: 'gallery', label: '研究成果', en: 'Gallery', icon: '<rect x="3" y="4" width="18" height="16" rx="2.2"/><circle cx="8.5" cy="9.5" r="1.5"/><path d="m5 18 4.5-4.5 3 3 3.5-3.5 3 2.5"/>' },
]
</script>

<template>
  <aside class="sidebar-nav" aria-label="主导航">
    <a class="sidebar-brand" href="#" @click.prevent="emit('navigate', 'overview')">
      <span class="sidebar-logo">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
          <path d="M4 19V9M10 19V5M16 19v-6M22 19H2" />
        </svg>
      </span>
      <span class="sidebar-brand-copy">
        <strong>Spatial Intelligence</strong>
        <small>儿童医疗可达性</small>
      </span>
    </a>

    <nav class="sidebar-links">
      <button
        v-for="item in items"
        :key="item.id"
        type="button"
        class="sidebar-link"
        :class="{ active: active === item.id }"
        :aria-current="active === item.id ? 'page' : undefined"
        :title="item.en"
        @click="emit('navigate', item.id)"
      >
        <svg class="sidebar-link-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" v-html="item.icon" />
        <span class="sidebar-link-label">{{ item.label }}</span>
      </button>
    </nav>

    <div class="sidebar-footer">
      <button type="button" class="sidebar-status" @click="emit('navigate', 'overview')">
        <span class="status-dot" :class="statusVariant ?? 'unknown'" />
        <span class="sidebar-status-copy">
          <small>数据状态</small>
          <strong>{{ statusLabel ?? '未知' }}</strong>
        </span>
        <span class="sidebar-status-chevron">›</span>
      </button>
      <p class="sidebar-foot-note">武昌区儿童医疗资源空间可达性与优化分析平台</p>
    </div>
  </aside>
</template>

<style scoped>
.sidebar-nav {
  position: fixed;
  inset: 16px auto 16px 16px;
  z-index: 40;
  display: flex;
  width: 216px;
  flex-direction: column;
  padding: 18px 12px 14px;
  border: 1px solid var(--nav-border);
  border-radius: 22px;
  background: var(--nav-bg);
  box-shadow: var(--shadow-md);
}
.sidebar-brand { display: flex; align-items: center; gap: 11px; padding: 2px 10px 16px; text-decoration: none; }
.sidebar-logo {
  display: grid;
  width: 40px;
  height: 40px;
  flex: 0 0 auto;
  place-items: center;
  border-radius: 13px;
  color: var(--on-accent);
  background: var(--spring-highlight);
}
.sidebar-logo svg { width: 21px; height: 21px; }
.sidebar-brand-copy { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.sidebar-brand-copy strong { color: var(--nav-text); font-size: 14px; font-weight: 700; letter-spacing: -.01em; }
.sidebar-brand-copy small { color: var(--nav-muted); font-size: 11px; }

.sidebar-links { flex: 1; display: flex; flex-direction: column; gap: 3px; }
.sidebar-link {
  display: flex;
  align-items: center;
  gap: 11px;
  width: 100%;
  padding: 10px 12px;
  border: 0;
  border-radius: 13px;
  color: var(--nav-text);
  background: transparent;
  text-align: left;
  transition: background .16s ease, color .16s ease;
}
.sidebar-link:hover { background: var(--nav-selection); }
.sidebar-link.active { color: var(--green); background: var(--nav-selection); box-shadow: inset 2px 0 var(--green); }
.sidebar-link-icon { width: 19px; height: 19px; flex: 0 0 auto; }
.sidebar-link-label { font-size: 13px; font-weight: 600; }

.sidebar-footer { padding: 12px 2px 0; border-top: 1px solid var(--nav-border); }
.sidebar-status {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 10px 12px;
  border: 0;
  border-radius: 13px;
  background: var(--nav-selection);
  text-align: left;
  cursor: pointer;
  transition: transform .12s ease;
}
.sidebar-status:hover { transform: translateY(-1px); }
.status-dot { width: 8px; height: 8px; flex: 0 0 auto; border-radius: 50%; background: #a5b3c1; }
.status-dot.accepted { background: #4cbf95; }
.status-dot.pending { background: #e6b25c; }
.status-dot.synthetic { background: #e0a83e; }
.status-dot.failed { background: #d66a78; }
.sidebar-status-copy { display: flex; flex: 1; flex-direction: column; gap: 2px; min-width: 0; }
.sidebar-status-copy small { color: var(--nav-muted); font-size: 11px; }
.sidebar-status-copy strong { overflow: hidden; color: var(--nav-text); font-size: 12px; font-weight: 650; text-overflow: ellipsis; white-space: nowrap; }
.sidebar-status-chevron { color: var(--nav-muted); font-size: 16px; }
.sidebar-foot-note { margin: 12px 8px 0; color: var(--nav-muted); font-size: 10px; line-height: 1.55; }

@media (max-width: 1100px) {
  .sidebar-nav { position: static; width: 100%; height: auto; flex-direction: row; align-items: center; gap: 10px; inset: auto; border-radius: 0; border-width: 0 0 1px 0; }
  .sidebar-brand { padding: 0; }
  .sidebar-brand-copy { display: none; }
  .sidebar-links { flex-direction: row; overflow-x: auto; }
  .sidebar-link { flex-direction: column; gap: 3px; padding: 8px 12px; }
  .sidebar-link-label { font-size: 11px; }
  .sidebar-footer { display: none; }
}
</style>
