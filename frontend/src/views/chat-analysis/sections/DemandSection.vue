<script setup lang="ts">
import { computed, h } from 'vue'
import { NDataTable, NEmpty, NGrid, NGridItem, NInput, NSpin, NStatistic, NTag } from 'naive-ui'
import type { DataTableColumns } from 'naive-ui'
import SectionHeader from '../components/SectionHeader.vue'
import type { ReportExportParams, DemandData, DemandItemData } from '@/api/modules/chat-analysis-report'
import { useClientFilters } from '../composables/useSectionFilters'
import { useReportExport } from '../composables/useReportExport'

const props = defineProps<{
  data: DemandData | null
  loading: boolean
  exportLocate: ReportExportParams
}>()

// ── 客户端筛选（与后端导出过滤同口径）：组别 / 诉求分类 chips + 关键字 ──
interface DemandRow extends DemandItemData {
  group: string
}
const rows = computed<DemandRow[]>(() =>
  (props.data?.groups ?? []).flatMap((g) => g.items.map((it) => ({ ...it, group: g.group_name }))),
)
const filters = useClientFilters<DemandRow>(rows, {
  chips: [
    { key: 'group', value: (r) => r.group },
    { key: 'category', value: (r) => r.category },
  ],
  text: (r) => [r.title, r.detail, r.category_label, r.customer_name],
})

// 分类码 → 中文标签（选项展示用；未知码回退原值）
const categoryLabelOf = computed(() => {
  const map: Record<string, string> = {}
  for (const row of rows.value) map[row.category] = row.category_label || row.category
  return map
})

// 筛选后按组重组块（组顺序保持后端返回顺序：部门表序 + 未绑定置底）
const filteredGroups = computed(() => {
  const order: string[] = []
  const grouped = new Map<string, DemandRow[]>()
  for (const row of rows.value) {
    if (!grouped.has(row.group)) { grouped.set(row.group, []); order.push(row.group) }
  }
  for (const row of filters.filtered.value) grouped.get(row.group)?.push(row)
  return order
    .map((name) => ({ name, items: grouped.get(name) ?? [] }))
    .filter((g) => g.items.length > 0)
})

// 分类标签配色（投诉红 / 反馈橙 / 建议绿，其余默认蓝）
const CATEGORY_TAG_TYPE: Record<string, 'default' | 'info' | 'success' | 'warning' | 'error'> = {
  consultation: 'info',
  feedback: 'warning',
  complaint: 'error',
  suggestion: 'success',
  order: 'info',
  irrelevant: 'default',
}

const columns: DataTableColumns<DemandRow> = [
  {
    title: '诉求分类', key: 'category', width: 100,
    render: (r) =>
      h(NTag, { type: CATEGORY_TAG_TYPE[r.category] ?? 'default', size: 'small', round: true }, { default: () => r.category_label || r.category || '-' }),
  },
  { title: '诉求标题', key: 'title', ellipsis: { tooltip: true } },
  { title: '说明', key: 'detail', ellipsis: { tooltip: true }, render: (r) => r.detail || '-' },
  {
    title: '来源客户', key: 'customer', width: 220,
    render: (r) => {
      const name = r.customer_name || '-'
      const room = r.room_name || r.roomid || ''
      return room ? `${name}（${room}）` : name
    },
  },
]

const summary = computed(() => props.data?.summary)
const topics = computed(() => props.data?.topics ?? [])
const topQuestions = computed(() => props.data?.top_questions ?? [])

const { exporting, exportModule } = useReportExport()
function onExport(): void {
  void exportModule('demand', {
    ...props.exportLocate,
    demand_group: filters.state.chips.group || null,
    demand_category: filters.state.chips.category || null,
    text: filters.state.text.trim() || null,
  })
}

const CHIP_LABELS: Record<string, string> = { group: '组别', category: '诉求分类' }
function groupChipList(): Array<{ label: string; value: string }> {
  return [{ label: '全部', value: '' }, ...filters.chipOptions('group').map((v) => ({ label: v, value: v }))]
}
function categoryChipList(): Array<{ label: string; value: string }> {
  return [
    { label: '全部', value: '' },
    ...filters.chipOptions('category').map((code) => ({ label: categoryLabelOf.value[code] ?? code, value: code })),
  ]
}
function chipList(key: string): Array<{ label: string; value: string }> {
  return key === 'category' ? categoryChipList() : groupChipList()
}
</script>

<template>
  <div>
    <section-header
      title="诉求内容分析"
      :exporting="exporting"
      :export-disabled="!rows.length"
      @export="onExport"
    />
    <n-spin :show="loading">
      <n-empty v-if="!data || !rows.length" description="暂无诉求内容分析（LLM 未产出或该报告未生成）" />
      <template v-else>
        <!-- 口径提示条 -->
        <div class="tip-bar">
          从聊天记录提取客户诉求并按六类分类（咨询/反馈/投诉/建议/订单成交/无关），按<b>群绑定负责人所属组别</b>分块展示；
          未绑定负责人的来源群归入「<b>未绑定</b>」组。分组按当前组织归属计算（负责人调整后历史报告分组随之更新）。
        </div>

        <!-- 统计摘要 -->
        <n-grid :cols="3" :x-gap="16" :y-gap="12" responsive="screen" class="summary-grid">
          <n-grid-item><n-statistic label="组数" :value="summary?.group_count ?? 0" /></n-grid-item>
          <n-grid-item><n-statistic label="诉求项" :value="summary?.item_count ?? 0" /></n-grid-item>
          <n-grid-item><n-statistic label="未绑定诉求" :value="summary?.unbound_count ?? 0" /></n-grid-item>
        </n-grid>

        <!-- 辅助摘要：主题分布 / 高频问题 -->
        <div v-if="topics.length || topQuestions.length" class="aux-grid">
          <div v-if="topics.length" class="aux-card">
            <div class="aux-title">主题分布</div>
            <div v-for="(t, i) in topics" :key="i" class="aux-line">
              <n-tag size="small" :bordered="false">{{ t.topic }}</n-tag>
              <span class="aux-count">{{ t.count }} 次</span>
              <span class="aux-sample">{{ t.sample_question || '' }}</span>
            </div>
          </div>
          <div v-if="topQuestions.length" class="aux-card">
            <div class="aux-title">高频问题</div>
            <div v-for="(q, i) in topQuestions" :key="i" class="aux-line">
              <span class="aux-q">{{ q.question }}</span>
              <span class="aux-count">{{ q.count }} 次</span>
            </div>
          </div>
        </div>

        <!-- 筛选工具条：组别 / 诉求分类 chips + 搜索 + 计数 -->
        <div v-for="key in ['group', 'category']" :key="key" class="chip-row">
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
            placeholder="搜索标题 / 说明 / 客户名…"
            style="width: 260px"
          />
          <span class="filter-count">筛选结果 {{ filters.filtered.value.length }} 项</span>
        </div>

        <!-- 按组别分块：组标题行 + 组内明细表 -->
        <n-empty v-if="!filteredGroups.length" description="无匹配诉求项" />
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
.aux-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 12px; margin-bottom: 12px; }
.aux-card { background: #fafbfd; border: 1px solid #eef1f6; border-radius: 4px; padding: 10px 12px; }
.aux-title { font-size: 13px; font-weight: 600; color: #374151; margin-bottom: 8px; }
.aux-line { display: flex; align-items: center; gap: 8px; margin-bottom: 6px; font-size: 12.5px; min-width: 0; }
.aux-line:last-child { margin-bottom: 0; }
.aux-q { color: #4b5563; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.aux-count { color: #9ca3af; font-size: 12px; white-space: nowrap; }
.aux-sample { color: #9ca3af; font-size: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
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
</style>
