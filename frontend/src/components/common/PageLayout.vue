<script setup lang="ts">
/**
 * PageLayout — 内容区自适应滚动布局组件
 *
 * 语义：固定 header / footer + 可滚动 body，用于页面内容超过视口时在
 * 内容区内部滚动，避免触发浏览器窗口滚动条。
 *
 * 高度约定：默认 calc(100vh - 104px) = 顶栏 64 + 内容区上下 padding 20×2，
 * 与 ConversationTestView.vue 的 .page-root 保持一致。
 *
 * Slots:
 *   - header: 可选，固定顶部（搜索/筛选条）
 *   - default: 可滚动主体（表格卡片等）
 *   - footer: 可选，固定底部（独立分页条）
 */
withDefaults(
  defineProps<{
    /** 内容区高度；默认 calc(100vh - 104px) */
    height?: string
  }>(),
  {
    height: 'calc(100vh - 104px)',
  },
)
</script>

<template>
  <div class="page-layout" :style="{ height }">
    <div v-if="$slots.header" class="page-layout__header">
      <slot name="header" />
    </div>
    <div class="page-layout__body">
      <slot />
    </div>
    <div v-if="$slots.footer" class="page-layout__footer">
      <slot name="footer" />
    </div>
  </div>
</template>

<style scoped>
.page-layout {
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.page-layout__header {
  flex-shrink: 0;
}

/* body 用 flex 列布局：单个 flex:1 的表格卡片可撑满并让表格 flexHeight 生效 */
.page-layout__body {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.page-layout__footer {
  flex-shrink: 0;
}
</style>
