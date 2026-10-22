<script setup lang="ts">
import type { NavSection } from './SectionNav.vue'
import type { SectionKey } from '../composables/useSectionState'

/**
 * 栏目内容区舞台：同一时刻仅当前选中栏目可见（v-show 保活——不销毁组件，
 * 各栏目已加载数据与筛选状态在切换间保留），栏目切换带淡入 + 上移动画。
 * 动画纯 CSS（~250ms ease-out），不阻塞数据加载与渲染。
 */
defineProps<{
  sections: NavSection[]
  active: SectionKey
}>()
</script>

<template>
  <div class="section-stage">
    <Transition
      v-for="s in sections"
      :key="s.key"
      name="section-fade"
    >
      <section v-show="s.key === active" class="section-pane" :data-section="s.key" :aria-hidden="s.key !== active">
        <slot :name="s.key" />
      </section>
    </Transition>
  </div>
</template>

<style scoped>
.section-stage {
  min-width: 0;
  flex: 1;
}

.section-pane {
  background: #fff;
  border-radius: 4px;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.04);
  padding: 16px;
}

.section-fade-enter-active {
  transition: opacity var(--motion-duration-slow) ease-out, transform var(--motion-duration-slow) ease-out;
}
.section-fade-leave-active {
  transition: opacity var(--motion-duration-fast) ease-in;
}
.section-fade-enter-from {
  opacity: 0;
  transform: translateY(8px);
}
.section-fade-leave-to {
  opacity: 0;
}
</style>
