<script setup lang="ts">
import { NEmpty, NGrid, NGridItem, NSpin, NStatistic, NTag } from 'naive-ui'
import SectionHeader from '../components/SectionHeader.vue'
import { slotLabels } from '../format'
import type { BehaviorData, ReportExportParams } from '@/api/modules/chat-analysis-report'
import { useReportExport } from '../composables/useReportExport'

const props = defineProps<{
  data: BehaviorData | null
  loading: boolean
  exportLocate: ReportExportParams
}>()

const { exporting, exportModule } = useReportExport()
function onExport(): void {
  void exportModule('behavior', props.exportLocate)
}
</script>

<template>
  <div>
    <section-header title="行为数据" :exporting="exporting" :export-disabled="!data" @export="onExport" />
    <n-spin :show="loading">
      <n-empty v-if="!data" description="暂无数据" />
      <template v-else>
        <n-grid :cols="4" :x-gap="16" :y-gap="16" responsive="screen">
          <n-grid-item><n-statistic label="客户消息总数" :value="data.customer_message_count ?? 0" /></n-grid-item>
          <n-grid-item><n-statistic label="@客服次数" :value="data.at_service_count ?? 0" /></n-grid-item>
          <n-grid-item><n-statistic label="活跃客户(≥10条)" :value="data.customer_active_layers?.active ?? 0" /></n-grid-item>
          <n-grid-item><n-statistic label="潜水客户(<3条)" :value="data.customer_active_layers?.lurker ?? 0" /></n-grid-item>
        </n-grid>
        <div v-if="data.slot_distribution" class="slot-list">
          <span class="slot-title">发言时段分布：</span>
          <n-tag v-for="(v, k) in data.slot_distribution" :key="k" size="small" class="slot-tag">
            {{ slotLabels[k] || k }}：{{ v.count }} ({{ v.percent }}%)
          </n-tag>
        </div>
      </template>
    </n-spin>
  </div>
</template>

<style scoped>
.slot-list { margin-top: 16px; display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.slot-title { font-size: 13px; color: #6b7280; }
.slot-tag { margin: 0; }
</style>
