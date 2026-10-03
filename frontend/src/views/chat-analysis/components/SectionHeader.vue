<script setup lang="ts">
import { NButton } from 'naive-ui'

/**
 * 栏目通用头部：标题 + 口径说明 + 右侧「导出」按钮（应用当前筛选，导出所见即所得）
 */
withDefaults(
  defineProps<{
    title: string
    subtitle?: string
    exporting?: boolean
    exportDisabled?: boolean
    showExport?: boolean
  }>(),
  { showExport: true },
)

const emit = defineEmits<{ export: [] }>()
</script>

<template>
  <div class="section-header">
    <div class="section-header-text">
      <h3 class="section-title">{{ title }}</h3>
      <p v-if="subtitle" class="section-subtitle">{{ subtitle }}</p>
    </div>
    <n-button
      v-if="showExport"
      type="primary"
      ghost
      size="small"
      :loading="exporting"
      :disabled="exportDisabled"
      @click="emit('export')"
    >
      导出
    </n-button>
  </div>
</template>

<style scoped>
.section-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}
.section-header-text {
  min-width: 0;
}
.section-title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: #1f2937;
}
.section-subtitle {
  margin: 4px 0 0;
  font-size: 12.5px;
  color: #9ca3af;
}
</style>
