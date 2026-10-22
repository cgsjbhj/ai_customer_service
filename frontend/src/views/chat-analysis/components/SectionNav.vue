<script setup lang="ts">
import type { SectionKey } from '../composables/useSectionState'

export interface NavSection {
  key: SectionKey
  /** 展示标题（含序号，如「一、一览图 KPI」） */
  title: string
}

defineProps<{
  sections: NavSection[]
  active: SectionKey
  /** 无数据栏目键集合（导航中灰显 + 角标，可点击展示空态） */
  emptyKeys: SectionKey[]
}>()

const emit = defineEmits<{ select: [key: SectionKey] }>()
</script>

<template>
  <nav class="section-nav" aria-label="报告栏目导航">
    <button
      v-for="s in sections"
      :key="s.key"
      type="button"
      class="nav-item"
      :class="{ 'nav-item--active': s.key === active, 'nav-item--empty': emptyKeys.includes(s.key) }"
      @click="emit('select', s.key)"
    >
      <span class="nav-title">{{ s.title }}</span>
      <span v-if="emptyKeys.includes(s.key)" class="nav-empty-badge">无数据</span>
    </button>
  </nav>
</template>

<style scoped>
.section-nav {
  display: flex;
  flex-direction: column;
  gap: 4px;
  position: sticky;
  top: 12px;
  align-self: flex-start;
  max-height: calc(100vh - 24px);
  overflow-y: auto;
}

.nav-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  width: 100%;
  padding: 9px 12px;
  border: none;
  border-left: 3px solid transparent;
  border-radius: 4px;
  background: transparent;
  color: #374151;
  font: inherit;
  font-size: 13.5px;
  text-align: left;
  cursor: pointer;
  transition: background-color var(--motion-duration-base) var(--motion-ease), border-color var(--motion-duration-base) var(--motion-ease), color var(--motion-duration-base) var(--motion-ease);
}
.nav-item:hover {
  background: #e8f2fe;
  color: #2d8cf0;
}
.nav-item--active {
  background: #ecf5ff;
  border-left-color: #2d8cf0;
  color: #2d8cf0;
  font-weight: 600;
}
.nav-item--empty {
  color: #b6bcc4;
}
.nav-item--empty:hover {
  color: #8a929c;
}
.nav-item--empty .nav-empty-badge {
  flex: none;
  font-size: 11px;
  line-height: 1;
  padding: 3px 6px;
  border-radius: 999px;
  background: #f3f4f6;
  color: #9ca3af;
}
.nav-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 窄屏：导航收纳为顶部横向滚动条，不挤压内容区 */
@media (max-width: 767px) {
  .section-nav {
    position: static;
    flex-direction: row;
    max-height: none;
    overflow-x: auto;
    overflow-y: hidden;
    padding-bottom: 4px;
  }
  .nav-item {
    width: auto;
    flex: none;
    border-left: none;
    border-bottom: 3px solid transparent;
  }
  .nav-item--active {
    border-left: none;
    border-bottom-color: #2d8cf0;
  }
}
</style>
