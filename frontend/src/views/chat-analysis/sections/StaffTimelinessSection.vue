<script setup lang="ts">
import { computed, h, ref } from 'vue'
import { NDataTable, NEmpty, NGrid, NGridItem, NInput, NSelect, NSpin, NStatistic, NTooltip } from 'naive-ui'
import type { DataTableColumns } from 'naive-ui'
import SectionHeader from '../components/SectionHeader.vue'
import { formatDuration, formatRate, P50_TIP, P90_TIP } from '../format'
import type {
  ReportExportParams,
  StaffTimelinessData,
  StaffTimelinessItem,
  SharedIndividualContrib,
  UnmatchedResponder,
} from '@/api/modules/chat-analysis-report'
import type { ReplyTimeBuckets } from '@/api/modules/chat-analysis-report'
import { useReportExport } from '../composables/useReportExport'

const props = defineProps<{
  data: StaffTimelinessData | null
  loading: boolean
  /** 月报模式：回复量为群·日口径，带口径注记 */
  isMonthly: boolean
  exportLocate: ReportExportParams
}>()

// ── 客户端筛选：部门 chip + 员工/企微id 搜索（与导出过滤同口径） ──
const departmentFilter = ref('')
const searchText = ref('')
const departmentOptions = computed(() => {
  const names = (props.data?.exclusive.departments ?? []).map((d) => d.department_name || '未命名部门')
  return [{ label: '全部部门', value: '' }, ...[...new Set(names)].map((n) => ({ label: n, value: n }))]
})
function matchStaff(staff: { staff_name: string | null; responder_wx_user_id?: string | null }): boolean {
  const q = searchText.value.trim().toLowerCase()
  if (!q) return true
  return (
    (staff.staff_name ?? '').toLowerCase().includes(q) ||
    (staff.responder_wx_user_id ?? '').toLowerCase().includes(q)
  )
}
const filteredDepartments = computed(() => {
  const departments = props.data?.exclusive.departments ?? []
  return departments
    .filter((d) => !departmentFilter.value || (d.department_name || '未命名部门') === departmentFilter.value)
    .map((d) => ({ ...d, staffs: d.staffs.filter(matchStaff) }))
})
const filteredSharedContrib = computed(() =>
  (props.data?.shared.individual_contrib ?? []).filter(matchStaff),
)
const filteredUnmatched = computed(() =>
  (props.data?.unmatched_responders ?? []).filter((u) => matchStaff({ staff_name: null, responder_wx_user_id: u.responder_wx_user_id })),
)

const { exporting, exportModule } = useReportExport()
function onExport(): void {
  void exportModule('staff-timeliness', {
    ...props.exportLocate,
    department: departmentFilter.value || null,
    text: searchText.value.trim() || null,
  })
}

// 带 ? 提示的指标表头（hover 显示含义说明）
function renderMetricHeader(label: string, tip: string) {
  return () =>
    h(NTooltip, { trigger: 'hover' }, {
      trigger: () => h('span', { class: 'header-help' }, `${label} ?`),
      default: () => tip,
    })
}

// 回复量列标题随报告模式区分：月报为群·日口径（每自然日每群记 1 整月累加），日报为时段内去重群数
const repliedRoomTitle = computed(() => (props.isMonthly ? '回复量(群·日)' : '回复量(群)'))
const exclusiveColumns = computed<DataTableColumns<StaffTimelinessItem>>(() => [
  { title: '员工 / 回复人', key: 'staff_name', width: 150, render: (r) => r.staff_name ?? r.responder_wx_user_id ?? '-' },
  { title: repliedRoomTitle.value, key: 'replied_room_count', width: 100, render: (r) => String(r.replied_room_count ?? 0) },
  { title: '发送消息量', key: 'message_count', width: 100, render: (r) => String(r.message_count ?? 0) },
  { title: '平均等待', key: 'avg_reply_seconds', width: 100, render: (r) => formatDuration(r.avg_reply_seconds) },
  { title: '中位等待', key: 'median_reply_seconds', width: 100, render: (r) => formatDuration(r.median_reply_seconds) },
  { title: renderMetricHeader('P90', P90_TIP), key: 'p90_reply_seconds', width: 100, render: (r) => formatDuration(r.p90_reply_seconds) },
  { title: '超时数', key: 'timeout_count', width: 80, render: (r) => String(r.timeout_count ?? 0) },
  { title: '超时率', key: 'timeout_rate', width: 80, render: (r) => formatRate(r.timeout_rate) },
  { title: '漏接', key: 'miss_count', width: 70, render: (r) => String(r.miss_count ?? 0) },
])
const sharedContribColumns = computed<DataTableColumns<SharedIndividualContrib>>(() => [
  { title: '首响员工', key: 'staff_name', width: 150, render: (r) => r.staff_name ?? r.responder_wx_user_id ?? '-' },
  { title: repliedRoomTitle.value, key: 'replied_room_count', width: 100, render: (r) => String(r.replied_room_count ?? 0) },
  { title: '首响次数', key: 'first_response_count', width: 90, render: (r) => String(r.first_response_count ?? 0) },
  { title: '发送消息量', key: 'message_count', width: 100, render: (r) => String(r.message_count ?? 0) },
  { title: '平均等待', key: 'avg_reply_seconds', width: 100, render: (r) => formatDuration(r.avg_reply_seconds) },
  { title: renderMetricHeader('P90', P90_TIP), key: 'p90_reply_seconds', width: 100, render: (r) => formatDuration(r.p90_reply_seconds) },
  { title: '超时数', key: 'timeout_count', width: 80, render: (r) => String(r.timeout_count ?? 0) },
  { title: '超时率', key: 'timeout_rate', width: 80, render: (r) => formatRate(r.timeout_rate) },
])

// ── 员工回复时间分桶矩阵（行=员工姓名，列=回复时间段，值=次数）────────
const REPLY_BUCKET_COLS: Array<{ key: keyof ReplyTimeBuckets; label: string }> = [
  { key: 'under_5', label: '0-5分' },
  { key: '5_10', label: '5-10分' },
  { key: '10_15', label: '10-15分' },
  { key: '15_30', label: '15-30分' },
  { key: 'over_30', label: '30分+' },
]
const REPLY_BUCKET_TIP = '该员工本时段已回复回合按等待时长细分：0-5 / 5-10 / 10-15 / 15-30 / 30 分钟以上，值为次数'
interface StaffBucketMatrixRow {
  rowKey: string
  department: string
  staff: string
  buckets: Partial<ReplyTimeBuckets>
  total: number
}
function bucketTotal(buckets: Partial<ReplyTimeBuckets> | undefined): number {
  return REPLY_BUCKET_COLS.reduce((sum, b) => sum + (buckets?.[b.key] ?? 0), 0)
}
const exclusiveBucketMatrixColumns: DataTableColumns<StaffBucketMatrixRow> = [
  { title: '部门', key: 'department', width: 120, ellipsis: { tooltip: true } },
  { title: '员工', key: 'staff', width: 140 },
  ...REPLY_BUCKET_COLS.map((b) => ({
    title: renderMetricHeader(b.label, REPLY_BUCKET_TIP),
    key: b.key,
    width: 90,
    render: (r: StaffBucketMatrixRow) => String(r.buckets[b.key] ?? 0),
  })),
  { title: '合计', key: 'total', width: 80, render: (r) => String(r.total) },
]
const sharedBucketMatrixColumns: DataTableColumns<StaffBucketMatrixRow> = [
  { title: '员工', key: 'staff', width: 140 },
  ...REPLY_BUCKET_COLS.map((b) => ({
    title: renderMetricHeader(b.label, REPLY_BUCKET_TIP),
    key: b.key,
    width: 90,
    render: (r: StaffBucketMatrixRow) => String(r.buckets[b.key] ?? 0),
  })),
  { title: '合计', key: 'total', width: 80, render: (r) => String(r.total) },
]
function toMatrixRow(
  rowKey: string,
  department: string,
  staff: { staff_id: number | null; staff_name: string | null; responder_wx_user_id?: string | null; reply_time_buckets?: Partial<ReplyTimeBuckets> },
): StaffBucketMatrixRow {
  return {
    rowKey,
    department,
    staff: staff.staff_name ?? staff.responder_wx_user_id ?? '-',
    buckets: staff.reply_time_buckets ?? {},
    total: bucketTotal(staff.reply_time_buckets),
  }
}
const exclusiveBucketRows = computed<StaffBucketMatrixRow[]>(() => {
  const rows: StaffBucketMatrixRow[] = []
  for (const dept of filteredDepartments.value) {
    for (const s of dept.staffs) rows.push(toMatrixRow(`d${dept.department_id}-s${s.staff_id}`, dept.department_name || '未命名部门', s))
  }
  // 未分配部门员工不纳入双轨统计：历史报告残留数据也不再渲染
  return rows
})
const sharedBucketRows = computed<StaffBucketMatrixRow[]>(() =>
  filteredSharedContrib.value.map((s) => toMatrixRow(`s-s${s.staff_id}`, '', s)),
)
const unmatchedColumns = computed<DataTableColumns<UnmatchedResponder>>(() => [
  { title: '回复人企微ID', key: 'responder_wx_user_id', width: 180 },
  { title: repliedRoomTitle.value, key: 'replied_room_count', width: 100, render: (r) => String(r.replied_room_count ?? 0) },
  { title: '回合数', key: 'reply_count', width: 90, render: (r) => String(r.reply_count ?? 0) },
  { title: '发送消息量', key: 'message_count', width: 100, render: (r) => String(r.message_count ?? 0) },
])
</script>

<template>
  <div>
    <section-header
      title="员工时效分布（独占 / 共享双轨）"
      :subtitle="isMonthly ? '回复量口径：每个自然日每个群记 1 次，整月累加' : undefined"
      :exporting="exporting"
      :export-disabled="!data"
      @export="onExport"
    />
    <n-spin :show="loading">
      <n-empty v-if="!data" description="暂无员工时效统计" />
      <template v-else>
        <!-- 筛选工具条：部门 + 员工搜索 -->
        <div class="toolbar">
          <n-select v-model:value="departmentFilter" :options="departmentOptions" size="small" placeholder="部门筛选" style="width: 180px" />
          <n-input v-model:value="searchText" size="small" clearable placeholder="搜索员工 / 企微id…" style="width: 220px" />
        </div>

        <!-- 独占组 -->
        <div class="track-title">独占组（单人单群 · 个人归责）</div>
        <n-grid :cols="5" :x-gap="16" :y-gap="12" responsive="screen" class="coverage-grid">
          <n-grid-item><n-statistic label="事件总数" :value="data.exclusive.coverage.total_event_count" /></n-grid-item>
          <n-grid-item><n-statistic label="已回复" :value="data.exclusive.coverage.answered_count" /></n-grid-item>
          <n-grid-item><n-statistic label="个人漏接" :value="data.exclusive.coverage.miss_count" /></n-grid-item>
          <n-grid-item><n-statistic label="机器人" :value="data.exclusive.coverage.bot_event_count" /></n-grid-item>
          <n-grid-item><n-statistic label="未匹配人工" :value="data.exclusive.coverage.unmatched_staff_event_count" /></n-grid-item>
        </n-grid>
        <div v-for="dept in filteredDepartments" :key="dept.department_id" class="dept-group">
          <div class="dept-title">{{ dept.department_name || '未命名部门' }}</div>
          <n-data-table
            v-if="dept.staffs.length"
            :columns="exclusiveColumns" :data="dept.staffs"
            :bordered="false" :single-line="false" :pagination="false" size="small"
          />
          <div v-else class="filter-empty">该部门无匹配员工</div>
        </div>
        <!-- 未分配部门员工不纳入双轨统计：历史报告残留数据也不再渲染 -->

        <!-- 共享组 -->
        <div class="track-title" style="margin-top:24px">共享组（多人多群 · 首响归属 + 团队漏接）</div>
        <n-grid :cols="4" :x-gap="16" :y-gap="12" responsive="screen" class="coverage-grid">
          <n-grid-item>
            <n-statistic :value="formatDuration(data.shared.team.first_response_p50_seconds)">
              <template #label>
                <n-tooltip trigger="hover">
                  <template #trigger><span class="header-help">团队首响P50 ?</span></template>
                  {{ P50_TIP }}
                </n-tooltip>
              </template>
            </n-statistic>
          </n-grid-item>
          <n-grid-item>
            <n-statistic :value="formatDuration(data.shared.team.first_response_p90_seconds)">
              <template #label>
                <n-tooltip trigger="hover">
                  <template #trigger><span class="header-help">团队首响P90 ?</span></template>
                  {{ P90_TIP }}
                </n-tooltip>
              </template>
            </n-statistic>
          </n-grid-item>
          <n-grid-item><n-statistic label="协同漏接数" :value="data.shared.team.team_miss_count" /></n-grid-item>
          <n-grid-item><n-statistic label="协同漏接率" :value="formatRate(data.shared.team.team_miss_rate)" /></n-grid-item>
        </n-grid>
        <div v-if="filteredSharedContrib.length" class="sub-title">个人首响贡献</div>
        <n-data-table
          v-if="filteredSharedContrib.length"
          :columns="sharedContribColumns" :data="filteredSharedContrib"
          :bordered="false" :single-line="false" :pagination="{ pageSize: 10 }" size="small"
        />

        <!-- 员工回复时间分桶矩阵：行=员工，列=回复时间段，值=次数 -->
        <div v-if="exclusiveBucketRows.length" class="track-title" style="margin-top:24px">绑定员工回复时间细分（独占组）</div>
        <n-data-table
          v-if="exclusiveBucketRows.length"
          :columns="exclusiveBucketMatrixColumns" :data="exclusiveBucketRows"
          :bordered="false" :single-line="false" :pagination="false" size="small"
        />
        <div v-if="sharedBucketRows.length" class="track-title" style="margin-top:24px">绑定员工回复时间细分（共享组 · 首响归属）</div>
        <n-data-table
          v-if="sharedBucketRows.length"
          :columns="sharedBucketMatrixColumns" :data="sharedBucketRows"
          :bordered="false" :single-line="false" :pagination="false" size="small"
        />

        <!-- 未匹配回复人 -->
        <template v-if="data.unmatched_responders.length">
          <div class="track-title" style="margin-top:24px">未匹配回复人（待维护绑定/员工主数据）</div>
          <n-data-table
            v-if="filteredUnmatched.length"
            :columns="unmatchedColumns" :data="filteredUnmatched"
            :bordered="false" :single-line="false" :pagination="false" size="small"
          />
          <div v-else class="filter-empty">无匹配的未匹配回复人</div>
        </template>
      </template>
    </n-spin>
  </div>
</template>

<style scoped>
.toolbar { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; align-items: center; }
.header-help { cursor: help; border-bottom: 1px dashed currentColor; }
.sub-title { font-size: 14px; font-weight: 600; color: #2d8cf0; margin-bottom: 8px; padding-left: 8px; border-left: 3px solid #2d8cf0; }
.track-title { font-size: 15px; font-weight: 600; color: #1f2937; margin: 4px 0 12px; padding-left: 10px; border-left: 4px solid #2d8cf0; }
.dept-group { margin-bottom: 20px; }
.dept-group:last-child { margin-bottom: 0; }
.dept-title { font-size: 14px; font-weight: 600; color: #2d8cf0; margin-bottom: 8px; padding-left: 8px; border-left: 3px solid #2d8cf0; }
.coverage-grid { margin-bottom: 12px; }
.filter-empty { padding: 12px 0; font-size: 13px; color: #9ca3af; }
</style>
