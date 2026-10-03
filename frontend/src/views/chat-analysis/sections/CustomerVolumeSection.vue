<script setup lang="ts">
import { computed } from 'vue'
import { NDataTable, NEmpty, NInput, NSpin } from 'naive-ui'
import type { DataTableColumns } from 'naive-ui'
import SectionHeader from '../components/SectionHeader.vue'
import type { CustomerVolumeItem, CustomerVolumeData, ReportExportParams } from '@/api/modules/chat-analysis-report'
import { useClientFilters } from '../composables/useSectionFilters'
import { useReportExport } from '../composables/useReportExport'

const props = defineProps<{
  data: CustomerVolumeData | null
  loading: boolean
  exportLocate: ReportExportParams
}>()

// ── 客户端筛选（与导出过滤同口径）：关键字（客户名/企微id） ──
const items = computed(() => props.data?.items ?? [])
const filters = useClientFilters<CustomerVolumeItem>(items, {
  text: (r) => [r.customer_name ?? '', r.customer_wx_user_id],
})
const filteredItems = filters.filtered

const columns: DataTableColumns<CustomerVolumeItem> = [
  { title: '排名', key: 'rank', width: 70, render: (_r, i) => i + 1 },
  { title: '客户', key: 'customer_name', render: (r) => r.customer_name ?? r.customer_wx_user_id },
  { title: '咨询回合数', key: 'turn_count', width: 120 },
]

const { exporting, exportModule } = useReportExport()
function onExport(): void {
  void exportModule('customer-volume', {
    ...props.exportLocate,
    text: filters.state.text.trim() || null,
  })
}
</script>

<template>
  <div>
    <section-header title="客户咨询量 TOP" :exporting="exporting" :export-disabled="!data || !items.length" @export="onExport" />
    <n-spin :show="loading">
      <n-empty v-if="!data || !items.length" description="暂无数据" />
      <template v-else>
        <div class="toolbar">
          <n-input v-model:value="filters.state.text" size="small" clearable placeholder="搜索客户名 / 企微id…" style="width: 220px" />
          <span class="filter-count">筛选结果 {{ filteredItems.length }} 条</span>
        </div>
        <n-data-table
          :columns="columns" :data="filteredItems"
          :bordered="false" :single-line="false" :pagination="false" size="small"
        />
      </template>
    </n-spin>
  </div>
</template>

<style scoped>
.toolbar { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; align-items: center; }
.filter-count { font-size: 12px; color: #9ca3af; white-space: nowrap; }
</style>
