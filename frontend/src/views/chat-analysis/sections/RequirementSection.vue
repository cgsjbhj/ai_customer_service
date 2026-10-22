<script setup lang="ts">
import { computed, h } from 'vue'
import { NButton, NDataTable, NEmpty, NGrid, NGridItem, NInput, NSpin, NStatistic, NTag, NTooltip } from 'naive-ui'
import type { DataTableColumns } from 'naive-ui'
import SectionHeader from '../components/SectionHeader.vue'
import { priorityType } from '../format'
import type {
  ReportExportParams,
  RequirementCustomerRef,
  RequirementData,
} from '@/api/modules/chat-analysis-report'
import { useClientFilters } from '../composables/useSectionFilters'
import { useReportExport } from '../composables/useReportExport'

const props = defineProps<{
  data: RequirementData | null
  loading: boolean
  exportLocate: ReportExportParams
}>()

const emit = defineEmits<{
  /** 客户名点击 → 跳转超时会话清单并按该客户筛选 */
  jumpCustomer: [name: string]
  /** 跳转聊天记录页（按日期 + 群定位） */
  jumpChat: [roomid: string | null | undefined]
}>()

// ── 客户端筛选（与后端导出过滤同口径）：组 / 优先级 / 模块 chips + 关键字 ──
interface ReqRow {
  group: string
  issue_summary: string
  requirement: string
  priority: 'P1' | 'P2' | 'P3'
  module: string
  customers: RequirementCustomerRef[]
}
const rows = computed<ReqRow[]>(() =>
  (props.data?.groups ?? []).flatMap((g) =>
    g.items.map((it) => ({
      group: g.group_name,
      issue_summary: it.issue_summary,
      requirement: it.requirement,
      priority: it.priority,
      module: it.module,
      customers: it.customers,
    })),
  ),
)
const filters = useClientFilters<ReqRow>(rows, {
  chips: [
    { key: 'group', value: (r) => r.group },
    { key: 'priority', value: (r) => r.priority },
    { key: 'module', value: (r) => r.module },
  ],
  text: (r) => [
    r.issue_summary, r.requirement, r.module,
    ...r.customers.map((c) => c.customer_name || c.customer_wx_user_id || ''),
  ],
})

// 筛选后按组重组块（组顺序保持原数据顺序）
const filteredGroups = computed(() => {
  const order: string[] = []
  const grouped = new Map<string, ReqRow[]>()
  for (const row of rows.value) {
    if (!grouped.has(row.group)) { grouped.set(row.group, []); order.push(row.group) }
  }
  for (const row of filters.filtered.value) grouped.get(row.group)?.push(row)
  return order
    .map((name) => ({ name, items: grouped.get(name) ?? [] }))
    .filter((g) => g.items.length > 0)
})

const columns: DataTableColumns<ReqRow> = [
  { title: '客户问题汇总', key: 'issue_summary', ellipsis: { tooltip: true } },
  { title: '提炼需求', key: 'requirement', ellipsis: { tooltip: true } },
  {
    title: '优先级', key: 'priority', width: 80,
    render: (r) => h(NTag, { type: priorityType[r.priority] ?? 'default', size: 'small', round: true }, { default: () => r.priority }),
  },
  { title: '模块', key: 'module', width: 100, render: (r) => r.module || '-' },
  {
    title: '来源客户（点击筛选超时会话）', key: 'customers', width: 260,
    render: (r) =>
      h('div', { class: 'cust-cell' }, r.customers.map((c, i) =>
        h(
          NTooltip,
          { key: i, trigger: 'hover' },
          {
            trigger: () =>
              h(
                'button',
                {
                  type: 'button',
                  class: 'cust-tag',
                  title: c.room_name || c.roomid || '',
                  onClick: () => {
                    const name = c.customer_name || c.customer_wx_user_id
                    if (name) emit('jumpCustomer', name)
                  },
                },
                c.customer_name || c.customer_wx_user_id || '-',
              ),
            default: () => c.room_name || c.roomid || '点击跳转超时会话清单并按该客户筛选',
          },
        )),
      ),
  },
  {
    title: '操作', key: 'action', width: 90,
    render: (r) => {
      const roomid = r.customers.find((c) => c.roomid)?.roomid
      return roomid
        ? h(NButton, { size: 'tiny', quaternary: true, type: 'primary', onClick: () => emit('jumpChat', roomid) }, { default: () => '查看聊天' })
        : '-'
    },
  },
]

const summary = computed(() => props.data?.summary)

const { exporting, exportModule } = useReportExport()
function onExport(): void {
  void exportModule('requirement', {
    ...props.exportLocate,
    group: filters.state.chips.group || null,
    priority: (filters.state.chips.priority || null) as 'P1' | 'P2' | 'P3' | null,
    biz_module: filters.state.chips.module || null,
    text: filters.state.text.trim() || null,
  })
}

const CHIP_LABELS: Record<string, string> = { group: '组', priority: '优先级', module: '模块' }
function chipList(key: string): Array<{ label: string; value: string }> {
  return [{ label: '全部', value: '' }, ...filters.chipOptions(key).map((v) => ({ label: v, value: v }))]
}
</script>

<template>
  <div>
    <section-header
      title="需求分析清单"
      :exporting="exporting"
      :export-disabled="!rows.length"
      @export="onExport"
    />
    <n-spin :show="loading">
      <n-empty v-if="!data || !rows.length" description="暂无需求清单（LLM 未产出或该报告未生成）" />
      <template v-else>
        <!-- 优先级口径提示条 -->
        <div class="tip-bar">
          从聊天记录提炼可排期需求，按部门组归类；<b>客户名称</b>为该需求的真实来源客户（可追溯到企微群），点击任一客户名跳到<b>超时会话清单</b>并按该客户筛选。
          优先级口径：<b>P1</b> 影响业务主流程 / 多客户高频；<b>P2</b> 影响效率或体验；<b>P3</b> 单客户 / 低频。
        </div>

        <!-- 统计摘要 -->
        <n-grid :cols="4" :x-gap="16" :y-gap="12" responsive="screen" class="summary-grid">
          <n-grid-item><n-statistic label="组数" :value="summary?.group_count ?? 0" /></n-grid-item>
          <n-grid-item><n-statistic label="需求项" :value="summary?.item_count ?? 0" /></n-grid-item>
          <n-grid-item><n-statistic label="P1 需求" :value="summary?.p1_count ?? 0" /></n-grid-item>
          <n-grid-item><n-statistic label="涉及客户" :value="summary?.customer_count ?? 0" /></n-grid-item>
        </n-grid>

        <!-- 筛选工具条：组 / 优先级 / 模块 chips + 搜索 + 计数 -->
        <div v-for="key in ['group', 'priority', 'module']" :key="key" class="chip-row">
          <span class="chip-label">{{ CHIP_LABELS[key] }}：</span>
          <button
            v-for="opt in chipList(key)"
            :key="opt.value"
            type="button"
            class="chip"
            :class="{ 'chip--active': filters.state.chips[key] === opt.value }"
            @click="filters.setChip(key, opt.value)"
          >
            {{ opt.label }}
          </button>
        </div>
        <div class="toolbar">
          <n-input
            v-model:value="filters.state.text"
            size="small" clearable
            placeholder="搜索问题 / 需求 / 客户名 / 模块…"
            style="width: 260px"
          />
          <span class="filter-count">筛选结果 {{ filters.filtered.value.length }} 项</span>
        </div>

        <!-- 按组分块：组标题行 + 组内明细表 -->
        <n-empty v-if="!filteredGroups.length" description="无匹配需求项" />
        <div v-for="g in filteredGroups" :key="g.name" class="group-block">
          <div class="group-row">
            <span>{{ g.name }}</span>
            <span class="group-count">{{ g.items.length }} 项</span>
          </div>
          <n-data-table
            :columns="columns" :data="g.items"
            :bordered="false" :single-line="false" :pagination="false" size="small"
          />
        </div>
      </template>
    </n-spin>
  </div>
</template>

<style scoped>
.tip-bar {
  font-size: 12.5px; color: #6b7280;
  background: #f7faff; border: 1px solid #e3eefc; border-radius: 4px;
  padding: 8px 12px; margin-bottom: 12px; line-height: 1.8;
}
.tip-bar b { color: #2d8cf0; }
.summary-grid { margin-bottom: 12px; }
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
.group-block { margin-bottom: 16px; }
.group-block:last-child { margin-bottom: 0; }
.group-row {
  display: flex; align-items: center; justify-content: space-between;
  padding: 8px 12px; margin-bottom: 6px;
  background: #f3f7fd; border-radius: 4px;
  font-weight: 600; color: #1a4b8c; font-size: 13px; letter-spacing: 0.5px;
}
.group-count { font-weight: 400; font-size: 12px; color: #6b8ab8; }
.cust-cell { display: flex; flex-wrap: wrap; gap: 4px; }
:deep(.cust-tag) {
  padding: 1px 8px; border-radius: 3px; border: 1px solid #d6e6fb;
  background: #eef5ff; color: #1a6fd4;
  font: inherit; font-size: 12px; cursor: pointer;
  transition: all var(--motion-duration-fast) var(--motion-ease);
}
:deep(.cust-tag:hover) { background: #2d8cf0; border-color: #2d8cf0; color: #fff; }
</style>
