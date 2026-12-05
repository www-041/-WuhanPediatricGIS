<script setup lang="ts">
import type { NavItem, PageId } from '../../types/nav'

defineProps<{ active: PageId }>()
const emit = defineEmits<{ navigate: [page: PageId]; details: [] }>()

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
        <strong>儿科医疗<br />空间决策平台</strong>
        <small>武汉市 · 武昌区</small>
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
        :title="item.label"
        @click="emit('navigate', item.id)"
      >
        <svg class="sidebar-link-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" v-html="item.icon" />
        <span class="sidebar-link-label">{{ item.label }}</span>
      </button>
    </nav>

    <div class="sidebar-footer">
      <button type="button" class="sidebar-link" @click="emit('details')">数据与方法</button>
    </div>
  </aside>
</template>

<style scoped>
.sidebar-nav {
  position: fixed;
  inset: 0 auto 0 0;
  z-index: 40;
  display: flex;
  width: 208px;
  flex-direction: column;
  padding: 18px 12px 14px;
  border-right: 1px solid var(--nav-border);
  background: var(--nav-bg);
}
.sidebar-brand { display: flex; align-items: center; gap: 11px; padding: 2px 10px 16px; text-decoration: none; }
.sidebar-logo {
  display: grid;
  width: 40px;
  height: 40px;
  flex: 0 0 auto;
  place-items: center;
  border-radius: 8px;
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
  border-radius: 8px;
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
