<script setup lang="ts">
import { computed, h, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  NButton,
  NCard,
  NCollapse,
  NCollapseItem,
  NDataTable,
  NEmpty,
  NGrid,
  NGridItem,
  NProgress,
  NRadioButton,
  NRadioGroup,
  NSelect,
  NSpace,
  NSpin,
  NStatistic,
  NTag,
  NTooltip,
} from 'naive-ui'
import type { DataTableColumns } from 'naive-ui'
import { loadingBar, message } from '@/plugins/naive-ui'

const router = useRouter()

// 跳转到群聊记录页（自动打开该群该日消息弹窗）—— 在新标签页打开
function jumpToChatRecord(roomid: string | null | undefined): void {
  if (!roomid || !selectedDate.value) {
    message.warning('缺少群信息，无法跳转')
    return
  }
  const { href } = router.resolve({ path: '/chat-records', query: { collect_date: selectedDate.value, roomid } })
  window.open(href, '_blank')
}
import {
  exportMonthlyTimeoutConversations,
  exportTimeoutConversations,
  getBehavior,
  getCustomerVolume,
  getDemand,
  getGroupReplyStats,
  getModuleStatus,
  getMonthlyReportDates,
  getMonthlyTimeoutConversations,
  getOverview,
  getProductIssues,
  getServiceQuality,
  getStaffTimeliness,
  getTimeoutConversations,
  listReportDateSlots,
  pushReportShare,
  SLOT_OPTIONS,
} from '@/api/modules/chat-analysis-report'
import type {
  BehaviorData,
  CustomerVolumeData,
  DemandData,
  GroupReplyStatsItem,
  ModuleStatusData,
  MonthlyReportDate,
  OverviewKpi,
  ProductIssuesData,
  ReplyTimeBuckets,
  ReportDateSlot,
  ServiceQualityData,
  StaffTimelinessData,
  StaffTimelinessItem,
  SharedIndividualContrib,
  TimeSlot,
  TimeoutConversationItem,
  UnmatchedResponder,
} from '@/api/modules/chat-analysis-report'

// ── 日报 / 月报 Tab ───────────────────────────────────
// 月报模式复用现有加载链路：selectedDate=月末日期、selectedSlot='month'，
// module-status 对月报的 LLM 栏目恒为空 → 按需加载自动跳过请求
type ReportMode = 'daily' | 'monthly'
const reportMode = ref<ReportMode>('daily')
const monthlyDates = ref<MonthlyReportDate[]>([])
const selectedMonthDate = ref<string | null>(null)
const loadingMonthlyDates = ref(false)
const isMonthly = computed(() => reportMode.value === 'monthly')
const monthOptions = computed(() => monthlyDates.value.map((m) => ({ label: m.report_month, value: m.report_date })))
const showReport = computed(() => (isMonthly.value ? !!selectedMonthDate.value : !!selectedDate.value))

// ── 日期 + 时段（日报） ────────────────────────────────
const availableSlots = ref<ReportDateSlot[]>([])
const selectedDate = ref<string | null>(null)
const selectedSlot = ref<TimeSlot>('day')
const loadingDates = ref(false)
const reloading = ref(false) // 报告整体加载中（禁用控件，防短时间重复点击）
const slotOptions = ref<{ label: string; value: TimeSlot }[]>([])
const dateOptions = ref<{ label: string; value: string }[]>([])

function rebuildOptions(): void {
  const have = new Set(
    availableSlots.value.filter((s) => s.report_date === selectedDate.value).map((s) => s.time_slot)
  )
  slotOptions.value = SLOT_OPTIONS.filter((o) => have.has(o.value))
  const dates = Array.from(new Set(availableSlots.value.map((s) => s.report_date)))
  dateOptions.value = dates.map((d) => ({ label: d, value: d }))
}

// ── 模块按需加载 ──────────────────────────────────────
type ModuleKey = 'overview' | 'behavior' | 'staff' | 'groupReply' | 'volume' | 'demand' | 'service' | 'product' | 'timeout'
const MODULE_KEYS: ModuleKey[] = ['overview', 'behavior', 'staff', 'groupReply', 'volume', 'demand', 'service', 'product', 'timeout']
// groupReply 无 module-status 信号（报告未生成时端点返回空列表），恒在展开时加载
const statusKeyOf: Partial<Record<ModuleKey, keyof ModuleStatusData>> = {
  overview: 'overview',
  behavior: 'behavior',
  staff: 'staff_timeliness',
  volume: 'customer_volume',
  demand: 'demand',
  service: 'service_quality',
  product: 'product_issues',
  timeout: 'timeout',
}
const loaded = reactive<Record<ModuleKey, boolean>>({ overview: false, behavior: false, staff: false, groupReply: false, volume: false, demand: false, service: false, product: false, timeout: false })
const loading = reactive<Record<ModuleKey, boolean>>({ overview: false, behavior: false, staff: false, groupReply: false, volume: false, demand: false, service: false, product: false, timeout: false })
const expandedNames = ref<string[]>(['overview'])

// ── 栏目编号：日报九栏（一~九）；月报六栏重排（一~六，含超时会话清单，仅统计白天时段） ──
const DAILY_SECTION_NOS = ['一', '二', '三', '四', '五', '六', '七', '八', '九']
const MONTHLY_SECTION_NOS = ['一', '二', '三', '四', '五', '六']
const DAILY_SECTION_INDEX: Partial<Record<ModuleKey, number>> = {
  overview: 0, staff: 1, groupReply: 2, timeout: 3, behavior: 4, demand: 5, service: 6, product: 7, volume: 8,
}
const MONTHLY_SECTION_INDEX: Partial<Record<ModuleKey, number>> = {
  overview: 0, staff: 1, groupReply: 2, timeout: 3, behavior: 4, volume: 5,
}
function sectionNo(key: ModuleKey): string {
  const idx = (isMonthly.value ? MONTHLY_SECTION_INDEX : DAILY_SECTION_INDEX)[key] ?? 0
  return (isMonthly.value ? MONTHLY_SECTION_NOS : DAILY_SECTION_NOS)[idx]
}

const moduleStatus = ref<ModuleStatusData | null>(null)
const overview = ref<OverviewKpi | null>(null)
const behavior = ref<BehaviorData | null>(null)
const staffTimeliness = ref<StaffTimelinessData | null>(null)
const groupReplyStats = ref<GroupReplyStatsItem[] | null>(null)
const customerVolume = ref<CustomerVolumeData | null>(null)
const demand = ref<DemandData | null>(null)
const serviceQuality = ref<ServiceQualityData | null>(null)
const productIssues = ref<ProductIssuesData | null>(null)

// ── 超时分页 ──────────────────────────────────────────
const timeoutItems = ref<TimeoutConversationItem[]>([])
const timeoutPagination = reactive({
  page: 1, pageSize: 10, itemCount: 0, showSizePicker: true, pageSizes: [10, 20, 50],
})

// ── 标签/类别映射 ──────────────────────────────────────
const slotLabels: Record<string, string> = {
  morning: '上午(6-12)', afternoon: '下午(12-18)', evening: '晚间(18-24)', night: '夜间(0-6)',
}
const demandCatLabels: Record<string, string> = {
  consultation: '咨询', feedback: '反馈', complaint: '投诉',
  suggestion: '建议', order: '成交', irrelevant: '无关',
}
const demandCatType: Record<string, 'info' | 'warning' | 'error' | 'success' | 'default'> = {
  consultation: 'info', feedback: 'warning', complaint: 'error',
  suggestion: 'success', order: 'success', irrelevant: 'default',
}
const productKindLabels: Record<string, string> = {
  product_pain: '产品痛点', activity_bug: '活动bug',
  copy_ambiguity: '文案歧义', feature_gap: '功能缺失',
}
const serviceCatLabels: Record<string, string> = {
  unresolved: '未解决', repeat_question: '重复追问', vague_answer: '回答含糊',
  shirk: '推诿', knowledge_gap: '知识盲区', slow_handling: '处理慢',
}
const severityType: Record<string, 'success' | 'warning' | 'error'> = {
  low: 'success', medium: 'warning', high: 'error',
}

// ── 格式化 ────────────────────────────────────────────
function formatMsgtime(ms: number | null): string {
  if (!ms) return '-'
  const d = new Date(ms)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}
// 后端返回浮点秒，先整体四舍五入到整数秒再做换算，避免 "24.30000000000001秒" 这类浮点尾数
function formatDuration(sec: number | null | undefined): string {
  if (sec === null || sec === undefined) return '未回复'
  const total = Math.round(sec)
  if (total < 60) return `${total}s`
  if (total < 3600) return `${Math.floor(total / 60)}分${total % 60}秒`
  return `${Math.floor(total / 3600)}时${Math.floor((total % 3600) / 60)}分`
}

// 分位数指标说明（表头 / 统计卡 hover 提示）
const P50_TIP = 'P50（中位数）：50% 的会话等待时间不超过该值，反映典型等待水平'
const P90_TIP = 'P90：90% 的会话等待时间不超过该值，反映最差 10% 客户的长尾等待体验'

// 带 ? 提示的指标表头（hover 显示含义说明）
function renderMetricHeader(label: string, tip: string) {
  return () =>
    h(NTooltip, { trigger: 'hover' }, {
      trigger: () => h('span', { class: 'header-help' }, `${label} ?`),
      default: () => tip,
    })
}
function formatRate(rate: number | undefined): string {
  if (rate === null || rate === undefined) return '0%'
  return `${Math.round(rate * 100)}%`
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
  const buckets = overview.value?.buckets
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

// ── 表格列 ────────────────────────────────────────────
// 回复量列标题随报告模式区分：月报为群·日口径（每自然日每群记 1 整月累加），日报为时段内去重群数
const repliedRoomTitle = computed(() => (isMonthly.value ? '回复量(群·日)' : '回复量(群)'))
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
  const exclusive = staffTimeliness.value?.exclusive
  if (!exclusive) return []
  const rows: StaffBucketMatrixRow[] = []
  for (const dept of exclusive.departments) {
    for (const s of dept.staffs) rows.push(toMatrixRow(`d${dept.department_id}-s${s.staff_id}`, dept.department_name || '未命名部门', s))
  }
  // 未分配部门员工不纳入双轨统计：历史报告残留数据也不再渲染
  return rows
})
const sharedBucketRows = computed<StaffBucketMatrixRow[]>(() => {
  const shared = staffTimeliness.value?.shared
  if (!shared) return []
  return shared.individual_contrib.map((s) => toMatrixRow(`s-s${s.staff_id}`, '', s))
})
const unmatchedColumns = computed<DataTableColumns<UnmatchedResponder>>(() => [
  { title: '回复人企微ID', key: 'responder_wx_user_id', width: 180 },
  { title: repliedRoomTitle.value, key: 'replied_room_count', width: 100, render: (r) => String(r.replied_room_count ?? 0) },
  { title: '回合数', key: 'reply_count', width: 90, render: (r) => String(r.reply_count ?? 0) },
  { title: '发送消息量', key: 'message_count', width: 100, render: (r) => String(r.message_count ?? 0) },
])
// 员工群回复统计（全群口径，不区分绑定关系）——回复量列标题随报告模式区分（月报群·日口径）
const groupReplyColumns = computed<DataTableColumns<GroupReplyStatsItem>>(() => [
  { title: '企微id', key: 'responder_wx_user_id', width: 200 },
  { title: '员工名', key: 'staff_name', width: 140, render: (r) => r.staff_name || '-' },
  { title: repliedRoomTitle.value, key: 'replied_room_count', width: 110, render: (r) => String(r.replied_room_count ?? 0) },
  { title: '发送消息总数', key: 'message_count', width: 120, render: (r) => String(r.message_count ?? 0) },
])
// 按部门分组展示：部门id升序、无部门归末尾「未分配部门」、组内保持回复量(群)降序；
// 全部无部门信息（历史数据）返回 null，模板回退单张总表
interface GroupReplyDepartmentGroup {
  departmentId: number
  departmentName: string
  items: GroupReplyStatsItem[]
}
const groupReplyGroups = computed<GroupReplyDepartmentGroup[] | null>(() => {
  const items = groupReplyStats.value ?? []
  if (!items.some((i) => i.department_id != null)) return null
  const grouped = new Map<number, GroupReplyDepartmentGroup>()
  const unassigned: GroupReplyStatsItem[] = []
  for (const i of items) {
    if (i.department_id == null) { unassigned.push(i); continue }
    const entry = grouped.get(i.department_id)
    if (entry) entry.items.push(i)
    else grouped.set(i.department_id, { departmentId: i.department_id, departmentName: i.department_name || '未命名部门', items: [i] })
  }
  const groups = [...grouped.values()].sort((a, b) => a.departmentId - b.departmentId)
  if (unassigned.length) groups.push({ departmentId: -1, departmentName: '未分配部门', items: unassigned })
  return groups
})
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
]

// ── 各模块加载 ────────────────────────────────────────
async function loadOverview(): Promise<void> {
  if (!selectedDate.value) return
  loading.overview = true
  try { overview.value = await getOverview(selectedDate.value, selectedSlot.value) }
  finally { loading.overview = false }
}
async function loadBehavior(): Promise<void> {
  if (!selectedDate.value) return
  loading.behavior = true
  try { behavior.value = await getBehavior(selectedDate.value, selectedSlot.value) }
  finally { loading.behavior = false }
}
async function loadStaff(): Promise<void> {
  if (!selectedDate.value) return
  loading.staff = true
  try { staffTimeliness.value = await getStaffTimeliness(selectedDate.value, selectedSlot.value) }
  finally { loading.staff = false }
}
async function loadGroupReply(): Promise<void> {
  if (!selectedDate.value) return
  loading.groupReply = true
  try { groupReplyStats.value = (await getGroupReplyStats(selectedDate.value, selectedSlot.value)).items }
  finally { loading.groupReply = false }
}
async function loadVolume(): Promise<void> {
  if (!selectedDate.value) return
  loading.volume = true
  try { customerVolume.value = await getCustomerVolume(selectedDate.value, selectedSlot.value) }
  finally { loading.volume = false }
}
async function loadDemand(): Promise<void> {
  if (!selectedDate.value) return
  loading.demand = true
  try { demand.value = await getDemand(selectedDate.value, selectedSlot.value) }
  finally { loading.demand = false }
}
async function loadService(): Promise<void> {
  if (!selectedDate.value) return
  loading.service = true
  try { serviceQuality.value = await getServiceQuality(selectedDate.value, selectedSlot.value) }
  finally { loading.service = false }
}
async function loadProduct(): Promise<void> {
  if (!selectedDate.value) return
  loading.product = true
  try { productIssues.value = await getProductIssues(selectedDate.value, selectedSlot.value) }
  finally { loading.product = false }
}
async function loadTimeout(): Promise<void> {
  if (!selectedDate.value) return
  loading.timeout = true
  try {
    // 月报模式走月度端点（月区间 + 仅白天时段）；selectedDate=月末日期，取前 7 位为月份
    const res = isMonthly.value
      ? await getMonthlyTimeoutConversations({
          report_month: selectedDate.value.slice(0, 7),
          page: timeoutPagination.page, page_size: timeoutPagination.pageSize,
        })
      : await getTimeoutConversations({
          report_date: selectedDate.value, time_slot: selectedSlot.value,
          page: timeoutPagination.page, page_size: timeoutPagination.pageSize,
        })
    timeoutItems.value = res.items
    timeoutPagination.itemCount = res.total
  } catch { timeoutItems.value = []; timeoutPagination.itemCount = 0 }
  finally { loading.timeout = false }
}
const loaders: Record<ModuleKey, () => Promise<void>> = {
  overview: loadOverview, behavior: loadBehavior, staff: loadStaff, groupReply: loadGroupReply, volume: loadVolume,
  demand: loadDemand, service: loadService, product: loadProduct,
  timeout: loadTimeout,
}

// 模块加载统一入口：失败时回退 loaded 标记（折叠后重新展开即可重试）并提示用户
async function runModule(key: ModuleKey): Promise<void> {
  loaded[key] = true
  try {
    await loaders[key]()
  } catch {
    loaded[key] = false
    message.error('模块加载失败，折叠后重新展开可重试')
  }
}

function ensureLoaded(key: ModuleKey): void {
  if (loaded[key]) return
  // 无数据模块直接标记已加载（展示空态），不发请求；无状态信号的模块（groupReply）恒加载
  const statusKey = statusKeyOf[key]
  if (statusKey && moduleStatus.value && !moduleStatus.value[statusKey]) { loaded[key] = true; return }
  void runModule(key)
}

function onExpand(names: Array<string | number>): void {
  expandedNames.value = names as string[]
  for (const n of names) ensureLoaded(n as ModuleKey)
}

function resetModules(): void {
  for (const k of MODULE_KEYS) { loaded[k] = false; loading[k] = false }
  moduleStatus.value = null
  overview.value = null; behavior.value = null; staffTimeliness.value = null; groupReplyStats.value = null; customerVolume.value = null
  demand.value = null; serviceQuality.value = null; productIssues.value = null
  timeoutItems.value = []; timeoutPagination.page = 1; timeoutPagination.itemCount = 0
  expandedNames.value = ['overview']
}

async function reloadAll(): Promise<void> {
  if (!selectedDate.value) return
  if (reloading.value) return // 防重入：短时间重复点击/切换时仅执行一次
  reloading.value = true
  loadingBar.start()
  try {
    resetModules()
    moduleStatus.value = await getModuleStatus(selectedDate.value, selectedSlot.value).catch(() => null)
    // 一览图默认展开 → 自动加载
    await runModule('overview')
  } finally {
    reloading.value = false
    loadingBar.finish()
  }
}

// ── 日期加载 ──────────────────────────────────────────
async function loadDates(): Promise<void> {
  loadingDates.value = true
  try {
    availableSlots.value = await listReportDateSlots()
    if (availableSlots.value.length > 0 && !selectedDate.value) {
      selectedDate.value = availableSlots.value[0].report_date
      selectedSlot.value = availableSlots.value[0].time_slot
    }
    rebuildOptions()
  } finally { loadingDates.value = false }
}

// ── 月报日期加载 + 模式切换 ───────────────────────────
async function loadMonthlyDates(): Promise<void> {
  loadingMonthlyDates.value = true
  try {
    monthlyDates.value = await getMonthlyReportDates()
    if (monthlyDates.value.length > 0 && !selectedMonthDate.value) {
      selectedMonthDate.value = monthlyDates.value[0].report_date
    }
  } finally { loadingMonthlyDates.value = false }
}

// 月报模式查询口径：selectedDate=月末日期、selectedSlot='month'，复用现有加载链路
function applyMonthlySelection(): void {
  selectedDate.value = selectedMonthDate.value
  selectedSlot.value = 'month'
}

function onMonthChange(value: string): void {
  selectedMonthDate.value = value
  applyMonthlySelection()
}

function onModeChange(mode: string | number): void {
  const next: ReportMode = mode === 'monthly' ? 'monthly' : 'daily'
  if (reportMode.value === next) return
  reportMode.value = next
  if (next === 'monthly') {
    if (selectedMonthDate.value) {
      applyMonthlySelection()
    } else {
      void loadMonthlyDates().then(() => {
        if (selectedMonthDate.value) applyMonthlySelection()
      })
    }
  } else if (availableSlots.value.length > 0) {
    const first = availableSlots.value[0]
    if (selectedDate.value === first.report_date && selectedSlot.value === first.time_slot) {
      void reloadAll() // 选中值无变化时 watch 不触发，手动重载
    } else {
      selectedDate.value = first.report_date
      selectedSlot.value = first.time_slot
    }
  }
}

function onTimeoutPageChange(page: number): void { timeoutPagination.page = page; void loadTimeout() }
function onTimeoutPageSizeChange(size: number): void { timeoutPagination.pageSize = size; timeoutPagination.page = 1; void loadTimeout() }

// 日期或时段切换 → 重置并重新加载（仅 module-status + 一览图）
// 月报模式下 selectedSlot='month' 不在日报时段选项内，跳过时段纠偏
watch([selectedDate, selectedSlot], () => {
  if (
    !isMonthly.value &&
    selectedDate.value &&
    !slotOptions.value.some((o) => o.value === selectedSlot.value)
  ) {
    if (slotOptions.value.length > 0) selectedSlot.value = slotOptions.value[0].value
  }
  if (selectedDate.value) void reloadAll()
})

// ── 导出 ──────────────────────────────────────────────
const exportingTimeout = ref(false)
async function onExportTimeout(): Promise<void> {
  if (!selectedDate.value) return
  exportingTimeout.value = true
  try {
    const res = isMonthly.value
      ? await exportMonthlyTimeoutConversations({ report_month: selectedDate.value.slice(0, 7) })
      : await exportTimeoutConversations({ report_date: selectedDate.value, time_slot: selectedSlot.value })
    const bin = atob(res.content_base64)
    const bytes = new Uint8Array(bin.length)
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i)
    const blob = new Blob([bytes], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url; a.download = res.filename
    document.body.appendChild(a); a.click(); document.body.removeChild(a)
    URL.revokeObjectURL(url)
    message.success('已开始下载')
  } finally { exportingTimeout.value = false }
}

onMounted(() => {
  void loadDates().then(() => {
    if (!selectedDate.value && availableSlots.value.length === 0) message.info('暂无已生成的报告')
  })
})

// ── 分享推送 ──────────────────────────────────────────
const sharing = ref(false)
async function onSharePush(): Promise<void> {
  if (!selectedDate.value) return
  sharing.value = true
  try {
    const res = await pushReportShare(selectedDate.value, selectedSlot.value)
    try {
      await navigator.clipboard.writeText(res.share_url)
      message.success('分享链接已推送至企微，并复制到剪贴板')
    } catch {
      message.success('分享链接已推送至企微（剪贴板不可用，请手动复制）')
    }
  } finally { sharing.value = false }
}
</script>

<template>
  <div class="chat-analysis-view">
    <!-- 顶部 日报/月报 Tab + 日期/月份选择 + 分享推送 -->
    <n-card title="聊天分析报告" :bordered="false" class="filter-card">
      <n-space vertical :size="12">
        <n-radio-group :value="reportMode" size="small" @update:value="onModeChange">
          <n-radio-button value="daily">日报</n-radio-button>
          <n-radio-button value="monthly">月报</n-radio-button>
        </n-radio-group>
        <n-space align="center" justify="space-between" wrap>
          <n-space v-if="!isMonthly" align="center" :size="12">
            <span class="filter-label">报告日期</span>
            <n-select v-model:value="selectedDate" :options="dateOptions" :loading="loadingDates" :disabled="reloading" placeholder="选择报告日期" style="width: 200px" />
            <span class="filter-label">时段</span>
            <n-select v-model:value="selectedSlot" :options="slotOptions" :disabled="reloading" placeholder="选择时段" style="width: 220px" />
          </n-space>
          <n-space v-else align="center" :size="12">
            <span class="filter-label">报告月份</span>
            <n-select :value="selectedMonthDate" :options="monthOptions" :loading="loadingMonthlyDates" :disabled="reloading" placeholder="选择月份" style="width: 200px" @update:value="onMonthChange" />
          </n-space>
          <n-space align="center" :size="12">
            <n-button type="primary" ghost :loading="sharing" :disabled="!showReport || reloading" @click="onSharePush">分享推送（企微）</n-button>
          </n-space>
        </n-space>
      </n-space>
    </n-card>

    <n-empty v-if="isMonthly && !showReport" description="暂无已生成的月报" class="monthly-empty" />
    <template v-else-if="showReport">
      <n-collapse :expanded-names="expandedNames" :default-expanded-names="['overview']" arrow-placement="left" @update:expanded-names="onExpand">
        <!-- 一、一览图（默认展开） -->
        <n-collapse-item :title="`${sectionNo('overview')}、一览图 KPI`" name="overview">
          <n-spin :show="loading.overview">
            <n-empty v-if="!overview" description="暂无数据" />
            <template v-else>
              <n-grid :cols="4" :x-gap="16" :y-gap="16" responsive="screen">
                <n-grid-item><n-statistic label="总回合数" :value="overview.total_turns" /></n-grid-item>
                <n-grid-item><n-statistic label="平均回复" :value="formatDuration(overview.avg_reply_seconds)" /></n-grid-item>
                <n-grid-item><n-statistic label="已回复数" :value="overview.answered_count" /></n-grid-item>
                <n-grid-item><n-statistic label="超时数" :value="overview.timeout_count" /></n-grid-item>
                <n-grid-item><n-statistic label="超时率" :value="formatRate(overview.timeout_rate)" /></n-grid-item>
                <n-grid-item><n-statistic label="未回复数" :value="overview.unanswered_count" /></n-grid-item>
                <n-grid-item><n-statistic label="客户数" :value="overview.customer_count" /></n-grid-item>
                <n-grid-item><n-statistic label="员工数" :value="overview.staff_count" /></n-grid-item>
              </n-grid>
              <!-- 回复时长分桶分布（总回合口径，行=分桶；员工级细分见「员工时效分布」区） -->
              <template v-if="overviewBuckets.length">
                <div class="dept-title" style="margin-top:16px">回复时长分桶分布（全部回合）</div>
                <n-data-table :columns="bucketColumns" :data="overviewBuckets" :bordered="false" :single-line="false" :pagination="false" size="small" />
              </template>
            </template>
          </n-spin>
        </n-collapse-item>

        <!-- 二、员工时效（独占 / 共享 双轨）—— 月报回复量为群·日口径 -->
        <n-collapse-item :title="`${sectionNo('staff')}、员工时效分布（独占 / 共享双轨）`" name="staff">
          <n-spin :show="loading.staff">
            <div v-if="isMonthly" class="mb-2 text-xs text-gray-400">回复量口径：每个自然日每个群记 1 次，整月累加</div>
            <n-empty v-if="!staffTimeliness" description="暂无员工时效统计" />
            <template v-else>
              <!-- 独占组 -->
              <div class="track-title">独占组（单人单群 · 个人归责）</div>
              <n-grid :cols="5" :x-gap="16" :y-gap="12" responsive="screen" class="coverage-grid">
                <n-grid-item><n-statistic label="事件总数" :value="staffTimeliness.exclusive.coverage.total_event_count" /></n-grid-item>
                <n-grid-item><n-statistic label="已回复" :value="staffTimeliness.exclusive.coverage.answered_count" /></n-grid-item>
                <n-grid-item><n-statistic label="个人漏接" :value="staffTimeliness.exclusive.coverage.miss_count" /></n-grid-item>
                <n-grid-item><n-statistic label="机器人" :value="staffTimeliness.exclusive.coverage.bot_event_count" /></n-grid-item>
                <n-grid-item><n-statistic label="未匹配人工" :value="staffTimeliness.exclusive.coverage.unmatched_staff_event_count" /></n-grid-item>
              </n-grid>
              <div v-for="dept in staffTimeliness.exclusive.departments" :key="dept.department_id" class="dept-group">
                <div class="dept-title">{{ dept.department_name || '未命名部门' }}</div>
                <n-data-table :columns="exclusiveColumns" :data="dept.staffs" :bordered="false" :single-line="false" :pagination="false" size="small" />
              </div>
              <!-- 未分配部门员工不纳入双轨统计：历史报告残留数据也不再渲染 -->

              <!-- 共享组 -->
              <div class="track-title" style="margin-top:24px">共享组（多人多群 · 首响归属 + 团队漏接）</div>
              <n-grid :cols="4" :x-gap="16" :y-gap="12" responsive="screen" class="coverage-grid">
                <n-grid-item>
                  <n-statistic :value="formatDuration(staffTimeliness.shared.team.first_response_p50_seconds)">
                    <template #label>
                      <n-tooltip trigger="hover">
                        <template #trigger><span class="header-help">团队首响P50 ?</span></template>
                        {{ P50_TIP }}
                      </n-tooltip>
                    </template>
                  </n-statistic>
                </n-grid-item>
                <n-grid-item>
                  <n-statistic :value="formatDuration(staffTimeliness.shared.team.first_response_p90_seconds)">
                    <template #label>
                      <n-tooltip trigger="hover">
                        <template #trigger><span class="header-help">团队首响P90 ?</span></template>
                        {{ P90_TIP }}
                      </n-tooltip>
                    </template>
                  </n-statistic>
                </n-grid-item>
                <n-grid-item><n-statistic label="协同漏接数" :value="staffTimeliness.shared.team.team_miss_count" /></n-grid-item>
                <n-grid-item><n-statistic label="协同漏接率" :value="formatRate(staffTimeliness.shared.team.team_miss_rate)" /></n-grid-item>
              </n-grid>
              <div v-if="staffTimeliness.shared.individual_contrib.length" class="sub-title">个人首响贡献</div>
              <n-data-table
                v-if="staffTimeliness.shared.individual_contrib.length"
                :columns="sharedContribColumns" :data="staffTimeliness.shared.individual_contrib"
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
              <div v-if="staffTimeliness.unmatched_responders.length" class="track-title" style="margin-top:24px">未匹配回复人（待维护绑定/员工主数据）</div>
              <n-data-table
                v-if="staffTimeliness.unmatched_responders.length"
                :columns="unmatchedColumns" :data="staffTimeliness.unmatched_responders"
                :bordered="false" :single-line="false" :pagination="false" size="small"
              />
            </template>
          </n-spin>
        </n-collapse-item>

        <!-- 三、员工群回复统计（全群口径，纯消息口径：发送过消息即计入，不依赖配对/绑定；按部门分表，历史数据回退单表） -->
        <n-collapse-item :title="`${sectionNo('groupReply')}、员工群回复统计（全群口径）`" name="groupReply">
          <n-spin :show="loading.groupReply">
            <div v-if="isMonthly" class="mb-2 text-xs text-gray-400">回复量口径：员工在群发送过消息即计入，每个自然日每个群记 1 次，整月累加</div>
            <n-empty v-if="!groupReplyStats || !groupReplyStats.length" description="暂无员工群回复统计" />
            <template v-else-if="groupReplyGroups">
              <div v-for="group in groupReplyGroups" :key="group.departmentId" class="dept-group">
                <div class="dept-title">{{ group.departmentName }}</div>
                <n-data-table
                  :columns="groupReplyColumns" :data="group.items"
                  :bordered="false" :single-line="false" :pagination="false" size="small"
                />
              </div>
            </template>
            <n-data-table
              v-else
              :columns="groupReplyColumns" :data="groupReplyStats"
              :bordered="false" :single-line="false" :pagination="{ pageSize: 20 }" size="small"
            />
          </n-spin>
        </n-collapse-item>

        <!-- 四、超时会话清单（按超时阈值）—— 月报模式仅统计白天(09:00-18:30)时段 -->
        <n-collapse-item name="timeout" :title="`${sectionNo('timeout')}、超时会话清单（按超时阈值）`">
          <template #header-extra>
            <n-button type="primary" ghost size="small" :loading="exportingTimeout" :disabled="!timeoutPagination.itemCount" @click.stop="onExportTimeout">导出 Excel</n-button>
          </template>
          <n-spin :show="loading.timeout">
            <div v-if="isMonthly" class="mb-2 text-xs text-gray-400">仅统计白天(09:00-18:30)时段</div>
            <n-empty v-if="!timeoutItems.length && !timeoutPagination.itemCount" description="暂无超时会话" />
            <n-data-table
              v-else
              remote
              :columns="timeoutColumns"
              :data="timeoutItems"
              :pagination="timeoutPagination"
              :bordered="false" :single-line="false" :max-height="500"
              size="small"
              @update:page="onTimeoutPageChange"
              @update:page-size="onTimeoutPageSizeChange"
            />
          </n-spin>
        </n-collapse-item>

        <!-- 五、行为数据 -->
        <n-collapse-item :title="`${sectionNo('behavior')}、行为数据`" name="behavior">
          <n-spin :show="loading.behavior">
            <n-empty v-if="!behavior" description="暂无数据" />
            <template v-else>
              <n-grid :cols="4" :x-gap="16" :y-gap="16" responsive="screen">
                <n-grid-item><n-statistic label="客户消息总数" :value="behavior.customer_message_count ?? 0" /></n-grid-item>
                <n-grid-item><n-statistic label="@客服次数" :value="behavior.at_service_count ?? 0" /></n-grid-item>
                <n-grid-item><n-statistic label="活跃客户(≥10条)" :value="behavior.customer_active_layers?.active ?? 0" /></n-grid-item>
                <n-grid-item><n-statistic label="潜水客户(<3条)" :value="behavior.customer_active_layers?.lurker ?? 0" /></n-grid-item>
              </n-grid>
              <div v-if="behavior.slot_distribution" class="slot-list">
                <span class="slot-title">发言时段分布：</span>
                <n-tag v-for="(v, k) in behavior.slot_distribution" :key="k" size="small" class="slot-tag">
                  {{ slotLabels[k] || k }}：{{ v.count }} ({{ v.percent }}%)
                </n-tag>
              </div>
            </template>
          </n-spin>
        </n-collapse-item>

        <!-- 六、诉求内容 —— LLM 栏目，月报不生成不渲染 -->
        <n-collapse-item v-if="!isMonthly" title="六、诉求内容分析" name="demand">
          <n-spin :show="loading.demand">
            <n-empty v-if="!demand || (!demand.topics?.length && !demand.demands?.length)" description="暂无数据" />
            <template v-else>
              <div v-if="demand.topics?.length" class="sub-title">主题分布</div>
              <div v-if="demand.topics?.length" class="topic-list">
                <div v-for="(t, idx) in demand.topics" :key="idx" class="topic-row">
                  <n-tag type="info" size="small" round>#{{ idx + 1 }}</n-tag>
                  <span class="topic-name">{{ t.topic }}</span>
                  <span class="topic-count">{{ t.count }} 次</span>
                  <span v-if="t.sample_question" class="topic-sample">{{ t.sample_question }}</span>
                </div>
              </div>
              <div v-if="demand.demands?.length" class="sub-title" style="margin-top:16px">诉求分类</div>
              <n-data-table
                v-if="demand.demands?.length"
                :columns="([
                  { title: '类别', key: 'category', width: 90, render: (r: Record<string, string>) => h(NTag, { type: demandCatType[r.category] || 'default', size: 'small', round: true }, { default: () => demandCatLabels[r.category] || r.category }) },
                  { title: '诉求', key: 'title' },
                  { title: '说明', key: 'detail', ellipsis: { tooltip: true } },
                  { title: '客户', key: 'customer_name', width: 120, ellipsis: { tooltip: true }, render: (r: Record<string, string>) => r.customer_name || r.customer_wx_user_id || '-' },
                  { title: '群', key: 'room_name', width: 140, ellipsis: { tooltip: true }, render: (r: Record<string, string>) => r.room_name || r.roomid || '-' },
                  { title: '操作', key: 'action', width: 90, render: (r: Record<string, string>) => r.roomid ? h(NButton, { size: 'tiny', quaternary: true, type: 'primary', onClick: () => jumpToChatRecord(r.roomid) }, { default: () => '查看聊天' }) : '-' },
                ] as any)"
                :data="demand.demands"
                :bordered="false" :single-line="false" :pagination="false" size="small"
              />
            </template>
          </n-spin>
        </n-collapse-item>

        <!-- 七、服务效果 -->
        <n-collapse-item v-if="!isMonthly" title="七、服务效果分析" name="service">
          <n-spin :show="loading.service">
            <n-empty v-if="!serviceQuality" description="暂无数据" />
            <template v-else>
              <n-grid :cols="3" :x-gap="16" :y-gap="16" responsive="screen">
                <n-grid-item>
                  <div class="metric-block">
                    <div class="metric-label">一次性解决率</div>
                    <n-progress
                      type="line"
                      :percentage="serviceQuality.resolution_rate != null ? Math.round(serviceQuality.resolution_rate * 100) : 0"
                      :status="serviceQuality.resolution_rate != null && serviceQuality.resolution_rate >= 0.8 ? 'success' : 'warning'"
                    />
                  </div>
                </n-grid-item>
                <n-grid-item><n-statistic label="闭环数" :value="serviceQuality.closed_loop_count ?? 0" /></n-grid-item>
                <n-grid-item><n-statistic label="未闭环数" :value="serviceQuality.unresolved_count ?? 0" /></n-grid-item>
              </n-grid>
              <div v-if="serviceQuality.script_shortcomings?.length" class="sub-title">话术短板</div>
              <ul v-if="serviceQuality.script_shortcomings?.length" class="dot-list">
                <li v-for="(s, i) in serviceQuality.script_shortcomings" :key="i">{{ s }}</li>
              </ul>
              <div v-if="serviceQuality.issues?.length" class="sub-title" style="margin-top:12px">服务质量问题</div>
              <n-data-table
                v-if="serviceQuality.issues?.length"
                :columns="([
                  { title: '类别', key: 'category', width: 100, render: (r: Record<string, string>) => serviceCatLabels[r.category] || r.category },
                  { title: '描述', key: 'description', ellipsis: { tooltip: true } },
                  { title: '员工', key: 'staff_name', width: 110, render: (r: Record<string, string>) => r.staff_name || '-' },
                ] as any)"
                :data="serviceQuality.issues"
                :bordered="false" :single-line="false" :pagination="{ pageSize: 10 }" size="small"
              />
            </template>
          </n-spin>
        </n-collapse-item>

        <!-- 八、产品/活动问题 -->
        <n-collapse-item v-if="!isMonthly" title="八、产品 / 活动问题" name="product">
          <n-spin :show="loading.product">
            <n-empty v-if="!productIssues || !productIssues.items?.length" description="暂无数据" />
            <n-data-table
              v-else
              :columns="([
                { title: '类别', key: 'kind', width: 110, render: (r: Record<string, string>) => h(NTag, { size: 'small', round: true }, { default: () => productKindLabels[r.kind] || r.kind }) },
                { title: '问题', key: 'title' },
                { title: '建议', key: 'detail', ellipsis: { tooltip: true } },
                { title: '严重度', key: 'severity', width: 90, render: (r: Record<string, string>) => h(NTag, { type: severityType[r.severity] || 'default', size: 'small' }, { default: () => r.severity }) },
                { title: '客户', key: 'customer_name', width: 120, ellipsis: { tooltip: true }, render: (r: Record<string, string>) => r.customer_name || r.customer_wx_user_id || '-' },
                { title: '群', key: 'room_name', width: 140, ellipsis: { tooltip: true }, render: (r: Record<string, string>) => r.room_name || r.roomid || '-' },
                { title: '操作', key: 'action', width: 90, render: (r: Record<string, string>) => r.roomid ? h(NButton, { size: 'tiny', quaternary: true, type: 'primary', onClick: () => jumpToChatRecord(r.roomid) }, { default: () => '查看聊天' }) : '-' },
              ] as any)"
              :data="productIssues.items"
              :bordered="false" :single-line="false" :pagination="{ pageSize: 10 }" size="small"
            />
          </n-spin>
        </n-collapse-item>

        <!-- 九、客户咨询量 TOP -->
        <n-collapse-item :title="`${sectionNo('volume')}、客户咨询量 TOP`" name="volume">
          <n-spin :show="loading.volume">
            <n-empty v-if="!customerVolume || !customerVolume.items?.length" description="暂无数据" />
            <n-data-table
              v-else
              :columns="([
                { title: '排名', key: 'rank', width: 70, render: (_r: unknown, i: number) => i + 1 },
                { title: '客户', key: 'customer_name', render: (r: Record<string, string>) => r.customer_name ?? r.customer_wx_user_id },
                { title: '咨询回合数', key: 'turn_count', width: 120 },
              ] as any)"
              :data="customerVolume.items"
              :bordered="false" :single-line="false" :pagination="false" size="small"
            />
          </n-spin>
        </n-collapse-item>
      </n-collapse>
    </template>

    <n-empty v-else description="该日期报告尚未生成" style="padding: 60px 0" />
  </div>
</template>

<style scoped>
.chat-analysis-view { padding: 16px; }
.filter-card { margin-bottom: 16px; }
.filter-label { font-size: 14px; color: #333; }

/* 模块头吸顶：长内容滚动时无需回顶部即可折叠模块 */
.chat-analysis-view :deep(.n-collapse-item__header) {
  position: sticky;
  top: 0;
  z-index: 2;
  background-color: #f5f7f9; /* 与 layout-content 背景一致，防止内容透出 */
}

/* 指标表头/统计卡 hover 提示样式 */
.header-help { cursor: help; border-bottom: 1px dashed currentColor; }

.slot-list { margin-top: 16px; display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.slot-title { font-size: 13px; color: #6b7280; }
.slot-tag { margin: 0; }

.sub-title { font-size: 14px; font-weight: 600; color: #2d8cf0; margin-bottom: 8px; padding-left: 8px; border-left: 3px solid #2d8cf0; }
.track-title { font-size: 15px; font-weight: 600; color: #1f2937; margin: 4px 0 12px; padding-left: 10px; border-left: 4px solid #2d8cf0; }
.topic-list { display: flex; flex-direction: column; gap: 10px; }
.topic-row { display: flex; align-items: center; gap: 10px; padding: 8px 12px; background: #f9fafb; border-radius: 6px; }
.topic-name { font-size: 14px; font-weight: 500; color: #1f2937; }
.topic-count { font-size: 13px; color: #6b7280; }
.topic-sample { font-size: 13px; color: #9ca3af; margin-left: auto; max-width: 400px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

.metric-block { display: flex; flex-direction: column; gap: 6px; }
.metric-label { font-size: 13px; color: #6b7280; }

.dot-list { margin: 8px 0 0; padding-left: 20px; }
.dot-list li { font-size: 13px; color: #374151; line-height: 1.8; }

.dept-group { margin-bottom: 20px; }
.dept-group:last-child { margin-bottom: 0; }
.dept-title { font-size: 14px; font-weight: 600; color: #2d8cf0; margin-bottom: 8px; padding-left: 8px; border-left: 3px solid #2d8cf0; }
.coverage-grid { margin-bottom: 12px; }

.atmosphere { font-size: 14px; color: #1f2937; margin-bottom: 12px; padding: 8px 12px; background: #fff7e6; border-radius: 4px; }
.muted { color: #9ca3af; font-size: 13px; }
</style>
