<script setup lang="ts">
import { computed } from 'vue'
import { NDataTable, NEmpty, NGrid, NGridItem, NSpin, NStatistic } from 'naive-ui'
import type { DataTableColumns } from 'naive-ui'
import SectionHeader from '../components/SectionHeader.vue'
import { formatDuration, formatRate } from '../format'
import type { OverviewKpi, ReportExportParams } from '@/api/modules/chat-analysis-report'
import { useReportExport } from '../composables/useReportExport'

const props = defineProps<{
  data: OverviewKpi | null
  loading: boolean
  /** 导出定位参数（报告日期/时段或月份，由壳计算） */
  exportLocate: ReportExportParams
}>()

const { exporting, exportModule } = useReportExport()
function onExport(): void {
  void exportModule('overview', props.exportLocate)
}

// 一览图 KPI 回复时长分桶分布（总回合口径，与后端 BUCKET_ORDER 对齐）
interface BucketRow { label: string; count: number; percent: string }
const OVERVIEW_BUCKET_DEFS: Array<{ key: keyof NonNullable<OverviewKpi['buckets']>; label: string }> = [
  { key: 'under_1', label: '<1分钟' },
  { key: '1_5', label: '1-5分钟' },
  { key: '5_15', label: '5-15分钟' },
  { key: '15_30', label: '15-30分钟' },
  { key: 'over_30', label: '>30分钟' },
  { key: 'unanswered', label: '未回复' },
]
const overviewBuckets = computed<BucketRow[]>(() => {
  const buckets = props.data?.buckets
  if (!buckets) return []
  const total = OVERVIEW_BUCKET_DEFS.reduce((sum, d) => sum + (buckets[d.key] ?? 0), 0) || 1
  return OVERVIEW_BUCKET_DEFS.map((d) => ({
    label: d.label,
    count: buckets[d.key] ?? 0,
    percent: `${Math.round(((buckets[d.key] ?? 0) / total) * 1000) / 10}%`,
  }))
})
const bucketColumns: DataTableColumns<BucketRow> = [
  { title: '分桶', key: 'label', width: 120 },
  { title: '次数', key: 'count', width: 100 },
  { title: '占比', key: 'percent', width: 100 },
]
</script>

<template>
  <div>
    <section-header title="一览图 KPI" :exporting="exporting" :export-disabled="!data" @export="onExport" />
    <n-spin :show="loading">
      <n-empty v-if="!data" description="暂无数据" />
      <template v-else>
        <n-grid :cols="4" :x-gap="16" :y-gap="16" responsive="screen">
          <n-grid-item><n-statistic label="总回合数" :value="data.total_turns" /></n-grid-item>
          <n-grid-item><n-statistic label="平均回复" :value="formatDuration(data.avg_reply_seconds)" /></n-grid-item>
          <n-grid-item><n-statistic label="已回复数" :value="data.answered_count" /></n-grid-item>
          <n-grid-item><n-statistic label="超时数" :value="data.timeout_count" /></n-grid-item>
          <n-grid-item><n-statistic label="超时率" :value="formatRate(data.timeout_rate)" /></n-grid-item>
          <n-grid-item><n-statistic label="未回复数" :value="data.unanswered_count" /></n-grid-item>
          <n-grid-item><n-statistic label="客户数" :value="data.customer_count" /></n-grid-item>
          <n-grid-item><n-statistic label="员工数" :value="data.staff_count" /></n-grid-item>
        </n-grid>
        <!-- 回复时长分桶分布（总回合口径，行=分桶；员工级细分见「员工时效分布」区） -->
        <template v-if="overviewBuckets.length">
          <div class="sub-title" style="margin-top:16px">回复时长分桶分布（全部回合）</div>
          <n-data-table :columns="bucketColumns" :data="overviewBuckets" :bordered="false" :single-line="false" :pagination="false" size="small" />
        </template>
      </template>
    </n-spin>
  </div>
</template>

<style scoped>
.sub-title { font-size: 14px; font-weight: 600; color: #2d8cf0; margin-bottom: 8px; padding-left: 8px; border-left: 3px solid #2d8cf0; }
</style>
