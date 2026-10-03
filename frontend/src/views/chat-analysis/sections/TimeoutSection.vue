<script setup lang="ts">
import { computed, h, reactive, ref, watch } from 'vue'
import { NButton, NDataTable, NEmpty, NInput, NSelect, NSpin, NTag } from 'naive-ui'
import type { DataTableColumns } from 'naive-ui'
import SectionHeader from '../components/SectionHeader.vue'
import { formatDuration, formatMsgtime } from '../format'
import {
  getMonthlyTimeoutConversations,
  getTimeoutConversations,
  type ReportExportParams,
  type TimeSlot,
  type TimeoutConversationItem,
} from '@/api/modules/chat-analysis-report'
import { useReportExport } from '../composables/useReportExport'

const props = defineProps<{
  /** 当前是否选中该栏目（首次选中才加载） */
  active: boolean
  /** module-status 标记该栏目是否有数据（无数据直接空态不请求） */
  enabled: boolean
  isMonthly: boolean
  reportDate: string | null
  timeSlot: TimeSlot
  /** 外部注入的客户名筛选（需求清单客户名点击跳转；seq 递增保证同值也能触发） */
  injected: { keyword: string; seq: number } | null
  exportLocate: ReportExportParams
}>()

const emit = defineEmits<{ jumpChat: [roomid: string | null | undefined] }>()

// ── 服务端筛选 + 分页（筛选变化重置页码） ──
const keyword = ref('')
const responder = ref<string | null>(null)
const statusFilter = ref<'' | 'timeout' | 'unanswered'>('')
const items = ref<TimeoutConversationItem[]>([])
const loading = ref(false)
const loadedOnce = ref(false)
const pagination = reactive({
  page: 1, pageSize: 10, itemCount: 0, showSizePicker: true, pageSizes: [10, 20, 50],
})
// 回复人选项：从已加载分页数据去重生成（可清空；服务端精确匹配）
const responderOptions = computed(() => {
  const names = new Set<string>()
  for (const it of items.value) {
    if (it.responder_type !== 1 && it.staff_name) names.add(it.staff_name)
  }
  return [...names].map((n) => ({ label: n, value: n }))
})

const { exporting, exportModule } = useReportExport()

async function load(): Promise<void> {
  if (!props.reportDate) return
  loading.value = true
  try {
    const filters = {
      keyword: keyword.value.trim() || null,
      responder: responder.value,
      status: statusFilter.value || null,
    }
    // 月报模式走月度端点（月区间 + 仅白天时段）；reportDate=月末日期，取前 7 位为月份
    const res = props.isMonthly
      ? await getMonthlyTimeoutConversations({
          report_month: props.reportDate.slice(0, 7),
          page: pagination.page, page_size: pagination.pageSize,
          ...filters,
        })
      : await getTimeoutConversations({
          report_date: props.reportDate, time_slot: props.timeSlot,
          page: pagination.page, page_size: pagination.pageSize,
          ...filters,
        })
    items.value = res.items
    pagination.itemCount = res.total
  } catch {
    items.value = []
    pagination.itemCount = 0
  } finally {
    loading.value = false
  }
}

/** 首次选中且有数据时加载（懒加载语义） */
watch(
  () => [props.active, props.enabled] as const,
  ([active, enabled]) => {
    if (active && enabled && !loadedOnce.value) {
      loadedOnce.value = true
      void load()
    }
  },
  { immediate: true },
)

/** 报告定位变化（日期/时段/模式）→ 清空数据与筛选，回到第一页；若栏目当前选中则重新加载 */
watch(
  () => [props.reportDate, props.timeSlot, props.isMonthly] as const,
  () => {
    loadedOnce.value = false
    items.value = []
    pagination.page = 1
    pagination.itemCount = 0
    keyword.value = ''
    responder.value = null
    statusFilter.value = ''
    if (props.active && props.enabled) {
      loadedOnce.value = true
      void load()
    }
  },
)

/** 外部注入筛选（需求清单客户名点击跳转）：应用关键字并加载 */
watch(
  () => props.injected,
  (injected) => {
    if (!injected || !injected.keyword) return
    if (props.active && props.enabled && !loadedOnce.value) loadedOnce.value = true
    keyword.value = injected.keyword
    pagination.page = 1
    if (props.active) void load()
  },
)

function onFilterChange(): void {
  pagination.page = 1
  void load()
}
function onPageChange(page: number): void {
  pagination.page = page
  void load()
}
function onPageSizeChange(size: number): void {
  pagination.pageSize = size
  pagination.page = 1
  void load()
}

function onExport(): void {
  void exportModule('timeout', {
    ...props.exportLocate,
    keyword: keyword.value.trim() || null,
    responder: responder.value,
    status: statusFilter.value || null,
  })
}

const timeoutColumns: DataTableColumns<TimeoutConversationItem> = [
  { title: '群名', key: 'room_name', width: 140, ellipsis: { tooltip: true }, render: (r) => r.room_name ?? '-' },
  { title: '客户', key: 'customer_name', width: 120, ellipsis: { tooltip: true }, render: (r) => r.customer_name ?? r.customer_wx_user_id },
  { title: '问题', key: 'question_content', ellipsis: { tooltip: true }, render: (r) => r.question_content ?? '-' },
  { title: '提问时间', key: 'question_msgtime', width: 150, render: (r) => formatMsgtime(r.question_msgtime) },
  { title: '回复人', key: 'staff_name', width: 100, render: (r) => (r.responder_type === 1 ? '机器人' : (r.staff_name ?? '-')) },
  { title: '等待时长', key: 'reply_duration_seconds', width: 110, render: (r) => formatDuration(r.reply_duration_seconds) },
  { title: '是否超时', key: 'is_timeout', width: 90, render: (r) => {
    const label = r.is_timeout === null ? '未回复' : (r.is_timeout ? '是' : '否')
    const type = r.is_timeout === null ? 'default' : (r.is_timeout ? 'error' : 'success')
    return h(NTag, { type, size: 'small', round: true }, { default: () => label })
  } },
  { title: '操作', key: 'action', width: 90, render: (r) => h(NButton, { size: 'tiny', quaternary: true, type: 'primary', onClick: () => emit('jumpChat', r.roomid) }, { default: () => '查看聊天' }) },
]
const hasData = computed(() => items.value.length > 0 || pagination.itemCount > 0)
</script>

<template>
  <div>
    <section-header
      title="超时会话清单（按超时阈值）"
      :subtitle="isMonthly ? '仅统计白天(09:00-18:30)时段' : undefined"
      :exporting="exporting"
      :export-disabled="!hasData"
      @export="onExport"
    />
    <n-spin :show="loading">
      <!-- 服务端筛选工具条：关键字 / 回复人 / 状态 -->
      <div class="toolbar">
        <n-input
          :value="keyword"
          size="small" clearable
          placeholder="搜索客户 / 群名 / 问题…"
          style="width: 220px"
          @update:value="(v: string) => { keyword = v }"
          @clear="onFilterChange"
          @keyup.enter="onFilterChange"
          @blur="onFilterChange"
        />
        <n-select
          v-model:value="responder"
          :options="responderOptions"
          size="small" clearable filterable
          placeholder="回复人"
          style="width: 140px"
          @update:value="onFilterChange"
        />
        <n-select
          v-model:value="statusFilter"
          :options="[
            { label: '全部状态', value: '' },
            { label: '仅超时', value: 'timeout' },
            { label: '仅未回复', value: 'unanswered' },
          ]"
          size="small"
          placeholder="状态"
          style="width: 130px"
          @update:value="onFilterChange"
        />
        <span v-if="pagination.itemCount" class="filter-count">筛选结果 {{ pagination.itemCount }} 条</span>
      </div>
      <n-empty v-if="!enabled" description="暂无超时会话" />
      <n-empty v-else-if="!hasData" description="暂无超时会话" />
      <n-data-table
        v-else
        remote
        :columns="timeoutColumns"
        :data="items"
        :pagination="pagination"
        :bordered="false" :single-line="false" :max-height="500"
        size="small"
        @update:page="onPageChange"
        @update:page-size="onPageSizeChange"
      />
    </n-spin>
  </div>
</template>

<style scoped>
.toolbar { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; align-items: center; }
.filter-count { font-size: 12px; color: #9ca3af; white-space: nowrap; }
</style>
