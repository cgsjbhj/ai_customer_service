<script setup lang="ts">
import { computed, h } from 'vue'
import { NButton, NDataTable, NEmpty, NInput, NSpin, NTag } from 'naive-ui'
import type { DataTableColumns } from 'naive-ui'
import SectionHeader from '../components/SectionHeader.vue'
import { productKindLabels, severityType } from '../format'
import type { ProductIssue, ProductIssuesData, ReportExportParams } from '@/api/modules/chat-analysis-report'
import { useClientFilters } from '../composables/useSectionFilters'
import { useReportExport } from '../composables/useReportExport'

const props = defineProps<{
  data: ProductIssuesData | null
  loading: boolean
  exportLocate: ReportExportParams
}>()

const emit = defineEmits<{ jumpChat: [roomid: string | null | undefined] }>()

// ── 客户端筛选（与导出过滤同口径）：类型 chip + 关键字（标题/建议） ──
const items = computed(() => props.data?.items ?? [])
const filters = useClientFilters<ProductIssue>(items, {
  chips: [{ key: 'kind', value: (r) => productKindLabels[r.kind] || r.kind }],
  text: (r) => [r.title, r.detail],
})
const filteredItems = filters.filtered

const columns: DataTableColumns<ProductIssue> = [
  { title: '类别', key: 'kind', width: 110, render: (r) => h(NTag, { size: 'small', round: true }, { default: () => productKindLabels[r.kind] || r.kind }) },
  { title: '问题', key: 'title' },
  { title: '建议', key: 'detail', ellipsis: { tooltip: true } },
  { title: '严重度', key: 'severity', width: 90, render: (r) => h(NTag, { type: severityType[r.severity] || 'default', size: 'small', round: true }, { default: () => r.severity }) },
  { title: '客户', key: 'customer_name', width: 120, ellipsis: { tooltip: true }, render: (r) => r.customer_name || r.customer_wx_user_id || '-' },
  { title: '群', key: 'room_name', width: 140, ellipsis: { tooltip: true }, render: (r) => r.room_name || r.roomid || '-' },
  { title: '操作', key: 'action', width: 90, render: (r) => r.roomid ? h(NButton, { size: 'tiny', quaternary: true, type: 'primary', onClick: () => emit('jumpChat', r.roomid) }, { default: () => '查看聊天' }) : '-' },
]

const { exporting, exportModule } = useReportExport()
function onExport(): void {
  void exportModule('product-issues', {
    ...props.exportLocate,
    category: filters.state.chips.kind || null,
    text: filters.state.text.trim() || null,
  })
}
</script>

<template>
  <div>
    <section-header title="产品 / 活动问题" :exporting="exporting" :export-disabled="!data || !items.length" @export="onExport" />
    <n-spin :show="loading">
      <n-empty v-if="!data || !items.length" description="暂无数据" />
      <template v-else>
        <!-- 筛选工具条：类型 chips + 搜索 + 计数 -->
        <div class="chip-row">
          <span class="chip-label">类型：</span>
          <button
            v-for="opt in [{ label: '全部', value: '' }, ...filters.chipOptions('kind').map((v) => ({ label: v, value: v }))]"
            :key="opt.value"
            type="button"
            class="chip"
            :class="{ 'chip--active': filters.state.chips.kind === opt.value }"
            @click="filters.setChip('kind', opt.value)"
          >
            {{ opt.label }}
          </button>
        </div>
        <div class="toolbar">
          <n-input v-model:value="filters.state.text" size="small" clearable placeholder="搜索问题 / 建议…" style="width: 220px" />
          <span class="filter-count">筛选结果 {{ filteredItems.length }} 条</span>
        </div>
        <n-data-table
          :columns="columns" :data="filteredItems"
          :bordered="false" :single-line="false" :pagination="{ pageSize: 10 }" size="small"
        />
      </template>
    </n-spin>
  </div>
</template>

<style scoped>
.chip-row { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-bottom: 6px; }
.chip-label { font-size: 13px; color: #6b7280; }
.chip {
  padding: 3px 11px; border: 1px solid #e5e7eb; background: #fff; border-radius: 999px;
  font: inherit; font-size: 12px; color: #4b5563; cursor: pointer;
  transition: all var(--motion-duration-fast) var(--motion-ease);
}
.chip:hover { border-color: #2d8cf0; color: #2d8cf0; }
.chip--active { background: #2d8cf0; border-color: #2d8cf0; color: #fff; }
.toolbar { display: flex; flex-wrap: wrap; gap: 8px; margin: 6px 0 12px; align-items: center; }
.filter-count { font-size: 12px; color: #9ca3af; white-space: nowrap; }
</style>
