<script setup lang="ts">
import { computed, h, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  NButton,
  NCard,
  NDataTable,
  NEmpty,
  NGrid,
  NGridItem,
  NProgress,
  NSelect,
  NSpace,
  NStatistic,
  NTag,
} from 'naive-ui'
import type { DataTableColumns } from 'naive-ui'
import { message } from '@/plugins/naive-ui'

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
  exportTimeoutConversations,
  getBehavior,
  getCustomerVolume,
  getDemand,
  getOverview,
  getProductIssues,
  getReportMarkdown,
  getRisk,
  getSegmentation,
  getSentiment,
  getServiceQuality,
  getStaffTimeliness,
  getTimeoutConversations,
  listReportDateSlots,
  SLOT_OPTIONS,
} from '@/api/modules/chat-analysis-report'
import type {
  BehaviorData,
  BucketCounts,
  CustomerVolumeData,
  DemandData,
  OverviewKpi,
  ProductIssuesData,
  ReportDateSlot,
  RiskData,
  SegmentationData,
  SentimentData,
  ServiceQualityData,
  StaffTimelinessData,
  TimeSlot,
  TimeoutConversationItem,
} from '@/api/modules/chat-analysis-report'

// ── 日期 + 时段 ───────────────────────────────────────
const availableSlots = ref<ReportDateSlot[]>([])
const selectedDate = ref<string | null>(null)
const selectedSlot = ref<TimeSlot>('day')
const loadingDates = ref(false)
// 按已选日期过滤出有时段的选项
const slotOptions = computed(() => {
  const have = new Set(
    availableSlots.value.filter((s) => s.report_date === selectedDate.value).map((s) => s.time_slot)
  )
  return SLOT_OPTIONS.filter((o) => have.has(o.value))
})
const dateOptions = computed(() => {
  const dates = Array.from(new Set(availableSlots.value.map((s) => s.report_date)))
  return dates.map((d) => ({ label: d, value: d }))
})

// ── 数据 ──────────────────────────────────────────────
const overview = ref<OverviewKpi | null>(null)
const behavior = ref<BehaviorData | null>(null)
const staffTimeliness = ref<StaffTimelinessData | null>(null)
const customerVolume = ref<CustomerVolumeData | null>(null)
const demand = ref<DemandData | null>(null)
const sentiment = ref<SentimentData | null>(null)
const serviceQuality = ref<ServiceQualityData | null>(null)
const productIssues = ref<ProductIssuesData | null>(null)
const risk = ref<RiskData | null>(null)
const segmentation = ref<SegmentationData | null>(null)
const loadingDetail = ref(false)

// ── 超时分页 ──────────────────────────────────────────
const timeoutItems = ref<TimeoutConversationItem[]>([])
const timeoutPagination = reactive({
  page: 1, pageSize: 10, itemCount: 0, showSizePicker: true, pageSizes: [10, 20, 50],
})

// ── 桶/标签/类别映射 ──────────────────────────────────
const bucketMeta: Record<string, { label: string; type: 'success' | 'info' | 'warning' | 'error' | 'default' }> = {
  under_1: { label: '<1分钟', type: 'success' },
  '1_5': { label: '1-5分钟', type: 'info' },
  '5_15': { label: '5-15分钟', type: 'info' },
  '15_30': { label: '15-30分钟', type: 'warning' },
  over_30: { label: '>30分钟', type: 'error' },
  unanswered: { label: '未回复', type: 'default' },
}
const bucketOrder = ['under_1', '1_5', '5_15', '15_30', 'over_30', 'unanswered'] as const

const tagLabels: Record<string, string> = {
  novice: '小白用户', veteran: '资深老客', picky: '挑剔型',
  fan: '忠实粉丝', bargain_hunter: '薅羊毛', regular: '普通客户',
}
const tagType: Record<string, 'info' | 'success' | 'warning' | 'error' | 'default'> = {
  novice: 'info', veteran: 'success', picky: 'warning',
  fan: 'success', bargain_hunter: 'warning', regular: 'default',
}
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
const riskKindLabels: Record<string, string> = {
  advertisement: '广告引流', public_opinion: '舆情',
  group_complaint: '群体投诉', violation: '违规', competitor: '竞品',
}
const severityType: Record<string, 'success' | 'warning' | 'error'> = {
  low: 'success', medium: 'warning', high: 'error',
}

// ── 一览图分桶行 ──────────────────────────────────────
const overviewBucketRows = computed(() => {
  if (!overview.value) return []
  const b = overview.value.buckets
  const total = bucketOrder.reduce((s, k) => s + (b[k] || 0), 0) || 1
  return bucketOrder.map((k) => ({
    key: k, label: bucketMeta[k].label, count: b[k] || 0,
    percent: Math.round(((b[k] || 0) / total) * 100),
    type: bucketMeta[k].type,
  }))
})

// ── 员工时效表格列 ────────────────────────────────────
// 员工行展示 5 个已回复分桶（移除 unanswered，未回复事件不归属员工），并补「回复量」「发送消息量」
const staffBucketOrder = ['under_1', '1_5', '5_15', '15_30', 'over_30'] as const
const staffTimelinessColumns = computed<DataTableColumns<any>>(() => [
  {
    title: '员工 / 回复人', key: 'staff_name', width: 160,
    render: (r: Record<string, string>) => r.staff_name ?? r.responder_wx_user_id ?? '-',
  },
  ...staffBucketOrder.map((k) => ({
    title: bucketMeta[k].label, key: k, width: 90,
    render: (r: any) => String((r.buckets as BucketCounts)[k] || 0),
  })),
  { title: '回复量', key: 'reply_count', width: 90, render: (r: any) => String(r.reply_count ?? 0) },
  { title: '发送消息量', key: 'message_count', width: 110, render: (r: any) => String(r.message_count ?? 0) },
])

// ── 超时会话表格列 ────────────────────────────────────
function formatMsgtime(ms: number | null): string {
  if (!ms) return '-'
  const d = new Date(ms)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}
function formatDuration(sec: number | null): string {
  if (sec === null || sec === undefined) return '未回复'
  if (sec < 60) return `${sec}s`
  if (sec < 3600) return `${Math.floor(sec / 60)}分${sec % 60}秒`
  return `${Math.floor(sec / 3600)}时${Math.floor((sec % 3600) / 60)}分`
}
const timeoutColumns: DataTableColumns<TimeoutConversationItem> = [
  { title: '群名', key: 'room_name', width: 140, ellipsis: { tooltip: true }, render: (r: TimeoutConversationItem) => r.room_name ?? '-' },
  { title: '客户', key: 'customer_name', width: 120, ellipsis: { tooltip: true }, render: (r: TimeoutConversationItem) => r.customer_name ?? r.customer_wx_user_id },
  { title: '问题', key: 'question_content', ellipsis: { tooltip: true }, render: (r: TimeoutConversationItem) => r.question_content ?? '-' },
  { title: '提问时间', key: 'question_msgtime', width: 150, render: (r: TimeoutConversationItem) => formatMsgtime(r.question_msgtime) },
  { title: '回复人', key: 'staff_name', width: 100, render: (r: TimeoutConversationItem) => (r.responder_type === 1 ? '机器人' : (r.staff_name ?? '-')) },
  { title: '等待时长', key: 'reply_duration_seconds', width: 110, render: (r: TimeoutConversationItem) => formatDuration(r.reply_duration_seconds) },
  { title: '分桶', key: 'bucket', width: 100, render: (r: TimeoutConversationItem) => {
    const m = bucketMeta[r.bucket] ?? { label: r.bucket, type: 'default' as const }
    return h(NTag, { type: m.type, size: 'small', round: true }, { default: () => m.label })
  } },
]

// ── 数据加载 ──────────────────────────────────────────
async function loadDates(): Promise<void> {
  loadingDates.value = true
  try {
    availableSlots.value = await listReportDateSlots()
    if (availableSlots.value.length > 0 && !selectedDate.value) {
      selectedDate.value = availableSlots.value[0].report_date
      selectedSlot.value = availableSlots.value[0].time_slot
    }
  } finally { loadingDates.value = false }
}

async function loadDetail(): Promise<void> {
  if (!selectedDate.value) return
  loadingDetail.value = true
  try {
    const d = selectedDate.value
    const s = selectedSlot.value
    const [ov, beh, st, cv, dm, se, sq, pi, rk, sg] = await Promise.all([
      getOverview(d, s).catch(() => null),
      getBehavior(d, s).catch(() => null),
      getStaffTimeliness(d, s).catch(() => null),
      getCustomerVolume(d, s).catch(() => null),
      getDemand(d, s).catch(() => null),
      getSentiment(d, s).catch(() => null),
      getServiceQuality(d, s).catch(() => null),
      getProductIssues(d, s).catch(() => null),
      getRisk(d, s).catch(() => null),
      getSegmentation(d, s).catch(() => null),
    ])
    overview.value = ov; behavior.value = beh; staffTimeliness.value = st; customerVolume.value = cv
    demand.value = dm; sentiment.value = se; serviceQuality.value = sq; productIssues.value = pi
    risk.value = rk; segmentation.value = sg
    timeoutPagination.page = 1
    await loadTimeout()
  } finally { loadingDetail.value = false }
}

async function loadTimeout(): Promise<void> {
  if (!selectedDate.value) return
  try {
    const res = await getTimeoutConversations({
      report_date: selectedDate.value, time_slot: selectedSlot.value,
      page: timeoutPagination.page, page_size: timeoutPagination.pageSize,
    })
    timeoutItems.value = res.items
    timeoutPagination.itemCount = res.total
  } catch { /* 报告未生成时 404 忽略 */ }
}
function onTimeoutPageChange(page: number): void { timeoutPagination.page = page; void loadTimeout() }
function onTimeoutPageSizeChange(size: number): void { timeoutPagination.pageSize = size; timeoutPagination.page = 1; void loadTimeout() }

// 日期或时段切换都重新加载
watch([selectedDate, selectedSlot], () => {
  // 切换日期后，若当前时段不在该日期可用列表里，自动选第一个可用时段
  if (selectedDate.value && !slotOptions.value.some((o) => o.value === selectedSlot.value)) {
    if (slotOptions.value.length > 0) selectedSlot.value = slotOptions.value[0].value
  }
  if (selectedDate.value) void loadDetail()
})

// ── 下载 ──────────────────────────────────────────────
const downloading = ref(false)
async function onDownloadMarkdown(): Promise<void> {
  if (!selectedDate.value) return
  downloading.value = true
  try {
    const res = await getReportMarkdown(selectedDate.value, selectedSlot.value)
    if (!res.markdown) { message.warning('该报告尚未生成 Markdown 内容'); return }
    const blob = new Blob([res.markdown], { type: 'text/markdown;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url; a.download = res.filename
    document.body.appendChild(a); a.click(); document.body.removeChild(a)
    URL.revokeObjectURL(url)
    message.success('已开始下载')
  } finally { downloading.value = false }
}

const exportingTimeout = ref(false)
async function onExportTimeout(): Promise<void> {
  if (!selectedDate.value) return
  exportingTimeout.value = true
  try {
    const res = await exportTimeoutConversations({ report_date: selectedDate.value, time_slot: selectedSlot.value })
    // base64 → 二进制字节 → Blob 下载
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
</script>

<template>
  <div class="chat-analysis-view">
    <!-- 顶部日期 + 时段 + 下载 -->
    <n-card title="聊天分析报告" :bordered="false" class="filter-card">
      <n-space align="center" justify="space-between" wrap>
        <n-space align="center" :size="12">
          <span class="filter-label">报告日期</span>
          <n-select v-model:value="selectedDate" :options="dateOptions" :loading="loadingDates" placeholder="选择报告日期" style="width: 200px" />
          <span class="filter-label">时段</span>
          <n-select v-model:value="selectedSlot" :options="slotOptions" placeholder="选择时段" style="width: 220px" />
        </n-space>
        <n-button type="primary" ghost :loading="downloading" :disabled="!selectedDate" @click="onDownloadMarkdown">下载报告 (.md)</n-button>
      </n-space>
    </n-card>

    <template v-if="selectedDate">
      <!-- 一、一览图 -->
      <n-card title="一、一览图 KPI" :bordered="false" class="section-card" :loading="loadingDetail">
        <n-empty v-if="!overview" description="暂无数据" />
        <template v-else>
          <n-grid :cols="5" :x-gap="16" :y-gap="16" responsive="screen">
            <n-grid-item><n-statistic label="总回合数" :value="overview.total_turns" /></n-grid-item>
            <n-grid-item><n-statistic label="平均回复(秒)" :value="overview.avg_reply_seconds" /></n-grid-item>
            <n-grid-item><n-statistic label="未回复数" :value="overview.unanswered_count" /></n-grid-item>
            <n-grid-item><n-statistic label="客户数" :value="overview.customer_count" /></n-grid-item>
            <n-grid-item><n-statistic label="员工数" :value="overview.staff_count" /></n-grid-item>
          </n-grid>
          <div class="bucket-list">
            <div v-for="row in overviewBucketRows" :key="row.key" class="bucket-row">
              <n-tag :type="row.type" size="small" round>{{ row.label }}</n-tag>
              <span class="bucket-count">{{ row.count }} 次</span>
              <span class="bucket-percent">{{ row.percent }}%</span>
            </div>
          </div>
        </template>
      </n-card>

      <!-- 二、员工时效 -->
      <n-card title="二、员工时效分布（按部门）" :bordered="false" class="section-card" :loading="loadingDetail">
        <n-empty v-if="!staffTimeliness" description="暂无员工时效统计" />
        <template v-else>
          <n-grid :cols="5" :x-gap="16" :y-gap="12" responsive="screen" class="coverage-grid">
            <n-grid-item><n-statistic label="事件总数" :value="staffTimeliness.coverage.total_event_count" /></n-grid-item>
            <n-grid-item><n-statistic label="已归属员工" :value="staffTimeliness.coverage.assigned_staff_event_count" /></n-grid-item>
            <n-grid-item><n-statistic label="未匹配人工回复" :value="staffTimeliness.coverage.unmatched_staff_event_count" /></n-grid-item>
            <n-grid-item><n-statistic label="机器人回复" :value="staffTimeliness.coverage.bot_event_count" /></n-grid-item>
            <n-grid-item><n-statistic label="未回复" :value="staffTimeliness.coverage.unanswered_event_count" /></n-grid-item>
          </n-grid>
          <div class="coverage-note">机器人回复和未回复仅用于覆盖对账，不归属员工。</div>
          <template v-if="staffTimeliness.departments.length || staffTimeliness.unassigned_department_staffs.length || staffTimeliness.unmatched_responders.length">
            <div v-for="dept in staffTimeliness.departments" :key="dept.department_id" class="dept-group">
              <div class="dept-title">{{ dept.department_name || '未命名部门' }}</div>
              <n-data-table
                :columns="staffTimelinessColumns"
                :data="dept.staffs"
                :bordered="false" :single-line="false" :pagination="false" size="small"
              />
            </div>
            <div v-if="staffTimeliness.unassigned_department_staffs.length" class="dept-group">
              <div class="dept-title">未分配部门员工</div>
              <n-data-table
                :columns="staffTimelinessColumns"
                :data="staffTimeliness.unassigned_department_staffs"
                :bordered="false" :single-line="false" :pagination="false" size="small"
              />
            </div>
            <div v-if="staffTimeliness.unmatched_responders.length" class="dept-group">
              <div class="dept-title">未匹配回复人（待维护员工主数据）</div>
              <n-data-table
                :columns="staffTimelinessColumns"
                :data="staffTimeliness.unmatched_responders"
                :bordered="false" :single-line="false" :pagination="false" size="small"
              />
            </div>
          </template>
          <n-empty v-else description="当前时段没有已归属员工回复；请结合上方机器人、未回复及未匹配人工回复数量核对。" />
        </template>
      </n-card>

      <!-- 三、行为数据 -->
      <n-card title="三、行为数据" :bordered="false" class="section-card" :loading="loadingDetail">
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
      </n-card>

      <!-- 四、诉求内容 -->
      <n-card title="四、诉求内容分析" :bordered="false" class="section-card" :loading="loadingDetail">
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
      </n-card>

      <!-- 五、客户情绪 -->
      <n-card title="五、客户情绪分析" :bordered="false" class="section-card" :loading="loadingDetail">
        <n-empty v-if="!sentiment" description="暂无数据" />
        <template v-else>
          <n-space :size="24" style="margin-bottom: 12px">
            <n-statistic label="正向" :value="sentiment.summary?.positive_count ?? 0" />
            <n-statistic label="中性" :value="sentiment.summary?.neutral_count ?? 0" />
            <n-statistic label="负向" :value="sentiment.summary?.negative_count ?? 0" />
            <n-statistic label="高烈度负面" :value="sentiment.summary?.high_intensity_negative ?? 0" />
          </n-space>
          <n-data-table
            v-if="sentiment.items?.length"
            :columns="([
              { title: '极性', key: 'polarity', width: 80, render: (r: Record<string, string>) => h(NTag, { type: r.polarity === 'positive' ? 'success' : (r.polarity === 'negative' ? 'error' : 'default'), size: 'small' }, { default: () => r.polarity }) },
              { title: '烈度', key: 'intensity', width: 80 },
              { title: '客户', key: 'customer_name', width: 120, ellipsis: { tooltip: true }, render: (r: Record<string, string>) => r.customer_name || r.customer_wx_user_id || '-' },
              { title: '群', key: 'room_name', width: 140, ellipsis: { tooltip: true }, render: (r: Record<string, string>) => r.room_name || r.roomid || '-' },
              { title: '对象', key: 'target_staff_name', width: 110, render: (r: Record<string, string>) => r.target_staff_name || r.target_wx_user_id || '-' },
              { title: '内容', key: 'content', ellipsis: { tooltip: true } },
              { title: '操作', key: 'action', width: 90, render: (r: Record<string, string>) => r.roomid ? h(NButton, { size: 'tiny', quaternary: true, type: 'primary', onClick: () => jumpToChatRecord(r.roomid) }, { default: () => '查看聊天' }) : '-' },
            ] as any)"
            :data="sentiment.items"
            :bordered="false" :single-line="false" :pagination="{ pageSize: 10 }" size="small"
          />
        </template>
      </n-card>

      <!-- 六、服务效果 -->
      <n-card title="六、服务效果分析" :bordered="false" class="section-card" :loading="loadingDetail">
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
      </n-card>

      <!-- 七、产品/活动问题 -->
      <n-card title="七、产品 / 活动问题" :bordered="false" class="section-card" :loading="loadingDetail">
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
      </n-card>

      <!-- 八、社群风险 -->
      <n-card title="八、社群风险" :bordered="false" class="section-card" :loading="loadingDetail">
        <n-empty v-if="!risk" description="暂无数据" />
        <template v-else>
          <div v-if="risk.group_atmosphere" class="atmosphere">群氛围：{{ risk.group_atmosphere }}</div>
          <n-data-table
            v-if="risk.items?.length"
            :columns="([
              { title: '类别', key: 'kind', width: 110, render: (r: Record<string, string>) => h(NTag, { type: 'warning', size: 'small', round: true }, { default: () => riskKindLabels[r.kind] || r.kind }) },
              { title: '描述', key: 'description', ellipsis: { tooltip: true } },
              { title: '严重度', key: 'severity', width: 90, render: (r: Record<string, string>) => h(NTag, { type: severityType[r.severity] || 'default', size: 'small' }, { default: () => r.severity }) },
            ] as any)"
            :data="risk.items"
            :bordered="false" :single-line="false" :pagination="{ pageSize: 10 }" size="small"
          />
          <div v-else class="muted">未识别到明显风险</div>
        </template>
      </n-card>

      <!-- 九、客户分层画像 -->
      <n-card title="九、客户分层画像" :bordered="false" class="section-card" :loading="loadingDetail">
        <n-empty v-if="!segmentation || !segmentation.items?.length" description="暂无数据" />
        <n-data-table
          v-else
          :columns="([
            { title: '客户', key: 'customer_name', render: (r: Record<string, string>) => r.customer_name || r.customer_wx_user_id },
            { title: '标签', key: 'tag', width: 120, render: (r: Record<string, string>) => h(NTag, { type: tagType[r.tag] || 'default', size: 'small', round: true }, { default: () => tagLabels[r.tag] || r.tag }) },
            { title: '依据', key: 'reason', ellipsis: { tooltip: true } },
            { title: '发言数', key: 'message_count', width: 90 },
          ] as any)"
          :data="segmentation.items"
          :bordered="false" :single-line="false" :pagination="{ pageSize: 15 }" size="small"
        />
      </n-card>

      <!-- 十、客户咨询量 TOP -->
      <n-card title="十、客户咨询量 TOP" :bordered="false" class="section-card" :loading="loadingDetail">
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
      </n-card>

      <!-- 十一、超时会话清单 -->
      <n-card title="十一、超 15 分钟未回复会话" :bordered="false" class="section-card">
        <template #header-extra>
          <n-button type="primary" ghost size="small" :loading="exportingTimeout" :disabled="!timeoutPagination.itemCount" @click="onExportTimeout">导出 Excel</n-button>
        </template>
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
      </n-card>
    </template>

    <n-empty v-else description="该日期报告尚未生成" style="padding: 60px 0" />
  </div>
</template>

<style scoped>
.chat-analysis-view { padding: 16px; }
.filter-card, .section-card { margin-bottom: 16px; }
.filter-label { font-size: 14px; color: #333; }

.bucket-list { margin-top: 20px; display: flex; flex-wrap: wrap; gap: 16px 32px; }
.bucket-row { display: flex; align-items: center; gap: 8px; min-width: 180px; }
.bucket-count { font-size: 14px; color: #1f2937; font-weight: 500; }
.bucket-percent { font-size: 13px; color: #6b7280; }

.slot-list { margin-top: 16px; display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.slot-title { font-size: 13px; color: #6b7280; }
.slot-tag { margin: 0; }

.sub-title { font-size: 14px; font-weight: 600; color: #2d8cf0; margin-bottom: 8px; padding-left: 8px; border-left: 3px solid #2d8cf0; }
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
.coverage-note { margin-bottom: 16px; color: #6b7280; font-size: 13px; }

.atmosphere { font-size: 14px; color: #1f2937; margin-bottom: 12px; padding: 8px 12px; background: #fff7e6; border-radius: 4px; }
.muted { color: #9ca3af; font-size: 13px; }
</style>
