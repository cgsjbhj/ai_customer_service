<script setup lang="ts">
import { computed } from 'vue'
import { NDataTable, NEmpty, NGrid, NGridItem, NInput, NProgress, NSpin, NStatistic } from 'naive-ui'
import type { DataTableColumns } from 'naive-ui'
import SectionHeader from '../components/SectionHeader.vue'
import { serviceCatLabels } from '../format'
import type { ReportExportParams, ServiceIssue, ServiceQualityData } from '@/api/modules/chat-analysis-report'
import { useClientFilters } from '../composables/useSectionFilters'
import { useReportExport } from '../composables/useReportExport'

const props = defineProps<{
  data: ServiceQualityData | null
  loading: boolean
  exportLocate: ReportExportParams
}>()

// ── 客户端筛选（与导出过滤同口径）：类型 chip + 关键字（描述/员工） ──
const issues = computed(() => props.data?.issues ?? [])
const filters = useClientFilters<ServiceIssue>(issues, {
  chips: [{ key: 'category', value: (r) => serviceCatLabels[r.category] || r.category }],
  text: (r) => [r.description, r.staff_name ?? ''],
})
const filteredIssues = filters.filtered

const columns: DataTableColumns<ServiceIssue> = [
  { title: '类别', key: 'category', width: 110, render: (r) => serviceCatLabels[r.category] || r.category },
  { title: '描述', key: 'description', ellipsis: { tooltip: true } },
  { title: '员工', key: 'staff_name', width: 110, render: (r) => r.staff_name || '-' },
]

const { exporting, exportModule } = useReportExport()
function onExport(): void {
  void exportModule('service-quality', {
    ...props.exportLocate,
    category: filters.state.chips.category || null,
    text: filters.state.text.trim() || null,
  })
}
</script>

<template>
  <div>
    <section-header title="服务效果分析" :exporting="exporting" :export-disabled="!data" @export="onExport" />
    <n-spin :show="loading">
      <n-empty v-if="!data" description="暂无数据" />
      <template v-else>
        <n-grid :cols="3" :x-gap="16" :y-gap="16" responsive="screen">
          <n-grid-item>
            <div class="metric-block">
              <div class="metric-label">一次性解决率</div>
              <n-progress
                type="line"
                :percentage="data.resolution_rate != null ? Math.round(data.resolution_rate * 100) : 0"
                :status="data.resolution_rate != null && data.resolution_rate >= 0.8 ? 'success' : 'warning'"
              />
            </div>
          </n-grid-item>
          <n-grid-item><n-statistic label="闭环数" :value="data.closed_loop_count ?? 0" /></n-grid-item>
          <n-grid-item><n-statistic label="未闭环数" :value="data.unresolved_count ?? 0" /></n-grid-item>
        </n-grid>
        <div v-if="data.script_shortcomings?.length" class="sub-title">话术短板</div>
        <ul v-if="data.script_shortcomings?.length" class="dot-list">
          <li v-for="(s, i) in data.script_shortcomings" :key="i">{{ s }}</li>
        </ul>

        <template v-if="issues.length">
          <div class="sub-title" style="margin-top:12px">服务质量问题</div>
          <!-- 筛选工具条：类型 chips + 搜索 + 计数 -->
          <div class="chip-row">
            <span class="chip-label">类型：</span>
            <button
              v-for="opt in [{ label: '全部', value: '' }, ...filters.chipOptions('category').map((v) => ({ label: v, value: v }))]"
              :key="opt.value"
              type="button"
              class="chip"
              :class="{ 'chip--active': filters.state.chips.category === opt.value }"
              @click="filters.setChip('category', opt.value)"
            >
              {{ opt.label }}
            </button>
          </div>
          <div class="toolbar">
            <n-input v-model:value="filters.state.text" size="small" clearable placeholder="搜索描述 / 员工…" style="width: 220px" />
            <span class="filter-count">筛选结果 {{ filteredIssues.length }} 条</span>
          </div>
          <n-data-table
            :columns="columns" :data="filteredIssues"
            :bordered="false" :single-line="false" :pagination="{ pageSize: 10 }" size="small"
          />
        </template>
      </template>
    </n-spin>
  </div>
</template>

<style scoped>
.sub-title { font-size: 14px; font-weight: 600; color: #2d8cf0; margin-bottom: 8px; padding-left: 8px; border-left: 3px solid #2d8cf0; }
.metric-block { display: flex; flex-direction: column; gap: 6px; }
.metric-label { font-size: 13px; color: #6b7280; }
.dot-list { margin: 8px 0 0; padding-left: 20px; }
.dot-list li { font-size: 13px; color: #374151; line-height: 1.8; }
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
