<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { NButton, NCard, NEmpty, NRadioButton, NRadioGroup, NSelect, NSpace } from 'naive-ui'
import { loadingBar, message } from '@/plugins/naive-ui'
import SectionNav, { type NavSection } from './components/SectionNav.vue'
import SectionStage from './components/SectionStage.vue'
import OverviewSection from './sections/OverviewSection.vue'
import StaffTimelinessSection from './sections/StaffTimelinessSection.vue'
import GroupReplyStatsSection from './sections/GroupReplyStatsSection.vue'
import TimeoutSection from './sections/TimeoutSection.vue'
import BehaviorSection from './sections/BehaviorSection.vue'
import RequirementSection from './sections/RequirementSection.vue'
import DemandSection from './sections/DemandSection.vue'
import ServiceQualitySection from './sections/ServiceQualitySection.vue'
import ProductIssuesSection from './sections/ProductIssuesSection.vue'
import CustomerVolumeSection from './sections/CustomerVolumeSection.vue'
import MinutesSection from './sections/MinutesSection.vue'
import {
  getBehavior,
  getCustomerVolume,
  getDemand,
  getGroupReplyStats,
  getMinutes,
  getModuleStatus,
  getMonthlyReportDates,
  getOverview,
  getProductIssues,
  getRequirements,
  getServiceQuality,
  getStaffTimeliness,
  listReportDateSlots,
  pushReportShare,
  SLOT_OPTIONS,
} from '@/api/modules/chat-analysis-report'
import type {
  BehaviorData,
  CustomerVolumeData,
  DemandData,
  GroupReplyStatsItem,
  MinutesData,
  ModuleStatusData,
  MonthlyReportDate,
  OverviewKpi,
  ProductIssuesData,
  ReportDateSlot,
  ReportExportParams,
  RequirementData,
  ServiceQualityData,
  StaffTimelinessData,
  TimeSlot,
} from '@/api/modules/chat-analysis-report'
import { useSectionState, type SectionKey } from './composables/useSectionState'
import { useReportExport } from './composables/useReportExport'

const router = useRouter()

// ── 栏目集：日报十一栏（…+ 实施/回访纪要）；月报七栏（纪要为纯算法解析条目，无 LLM 点评） ──
const DAILY_SECTIONS: NavSection[] = [
  { key: 'overview', title: '一、一览图 KPI' },
  { key: 'staff', title: '二、员工时效分布' },
  { key: 'groupReply', title: '三、员工群回复统计' },
  { key: 'timeout', title: '四、超时会话清单' },
  { key: 'behavior', title: '五、行为数据' },
  { key: 'requirement', title: '六、需求分析清单' },
  { key: 'demand', title: '七、诉求内容分析' },
  { key: 'service', title: '八、服务效果分析' },
  { key: 'product', title: '九、产品 / 活动问题' },
  { key: 'volume', title: '十、客户咨询量 TOP' },
  { key: 'minutes', title: '十一、实施 / 回访纪要' },
]
const MONTHLY_SECTIONS: NavSection[] = [
  { key: 'overview', title: '一、一览图 KPI' },
  { key: 'staff', title: '二、员工时效分布' },
  { key: 'groupReply', title: '三、员工群回复统计' },
  { key: 'timeout', title: '四、超时会话清单（白天）' },
  { key: 'behavior', title: '五、行为数据' },
  { key: 'volume', title: '六、客户咨询量 TOP' },
  { key: 'minutes', title: '七、实施 / 回访纪要' },
]

// ── 日报 / 月报 Tab ───────────────────────────────────
// 月报模式复用加载链路：selectedDate=月末日期、selectedSlot='month'，
// module-status 对月报的 LLM 栏目恒为空 → 左导航不渲染 LLM 栏目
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

// ── 各栏目数据（除超时清单自管加载外，数据在壳、栏目组件纯展示） ──
const moduleStatus = ref<ModuleStatusData | null>(null)
const overview = ref<OverviewKpi | null>(null)
const behavior = ref<BehaviorData | null>(null)
const staffTimeliness = ref<StaffTimelinessData | null>(null)
const groupReplyStats = ref<GroupReplyStatsItem[] | null>(null)
const customerVolume = ref<CustomerVolumeData | null>(null)
const requirement = ref<RequirementData | null>(null)
const demand = ref<DemandData | null>(null)
const serviceQuality = ref<ServiceQualityData | null>(null)
const productIssues = ref<ProductIssuesData | null>(null)
const minutes = ref<MinutesData | null>(null)

async function loadOverview(): Promise<void> {
  if (!selectedDate.value) return
  overview.value = await getOverview(selectedDate.value, selectedSlot.value)
}
async function loadBehavior(): Promise<void> {
  if (!selectedDate.value) return
  behavior.value = await getBehavior(selectedDate.value, selectedSlot.value)
}
async function loadStaff(): Promise<void> {
  if (!selectedDate.value) return
  staffTimeliness.value = await getStaffTimeliness(selectedDate.value, selectedSlot.value)
}
async function loadGroupReply(): Promise<void> {
  if (!selectedDate.value) return
  groupReplyStats.value = (await getGroupReplyStats(selectedDate.value, selectedSlot.value)).items
}
async function loadVolume(): Promise<void> {
  if (!selectedDate.value) return
  customerVolume.value = await getCustomerVolume(selectedDate.value, selectedSlot.value)
}
async function loadRequirement(): Promise<void> {
  if (!selectedDate.value) return
  requirement.value = await getRequirements(selectedDate.value, selectedSlot.value)
}
async function loadDemand(): Promise<void> {
  if (!selectedDate.value) return
  demand.value = await getDemand(selectedDate.value, selectedSlot.value)
}
async function loadService(): Promise<void> {
  if (!selectedDate.value) return
  serviceQuality.value = await getServiceQuality(selectedDate.value, selectedSlot.value)
}
async function loadProduct(): Promise<void> {
  if (!selectedDate.value) return
  productIssues.value = await getProductIssues(selectedDate.value, selectedSlot.value)
}
async function loadMinutes(): Promise<void> {
  if (!selectedDate.value) return
  minutes.value = await getMinutes(selectedDate.value, selectedSlot.value)
}
// 超时清单由 TimeoutSection 自管（服务端筛选 + 分页 + 外部注入筛选），此处占位保证键完整
const loaders: Record<SectionKey, () => Promise<void>> = {
  overview: loadOverview, behavior: loadBehavior, staff: loadStaff, groupReply: loadGroupReply,
  volume: loadVolume, requirement: loadRequirement, demand: loadDemand, service: loadService, product: loadProduct,
  minutes: loadMinutes, timeout: async () => {},
}

// ── 左侧导航状态：选中栏目 + 懒加载缓存 + module-status 门控 ──
const { activeSection, loading, selectSection, ensureLoaded, resetSections } = useSectionState({
  moduleStatus,
  loaders,
  onLoadError: () => message.error('栏目加载失败，切换栏目后可重试'),
})

const sections = computed(() => (isMonthly.value ? MONTHLY_SECTIONS : DAILY_SECTIONS))
// 无数据栏目（导航灰显 + 角标）：module-status 为 false 的栏目
const emptyKeys = computed<SectionKey[]>(() => {
  if (!moduleStatus.value) return []
  const statusKeyOf: Partial<Record<SectionKey, keyof ModuleStatusData>> = {
    overview: 'overview', behavior: 'behavior', staff: 'staff_timeliness', volume: 'customer_volume',
    requirement: 'requirement', demand: 'demand', service: 'service_quality', product: 'product_issues', timeout: 'timeout',
    minutes: 'minutes',
  }
  const keys: SectionKey[] = []
  for (const s of sections.value) {
    const statusKey = statusKeyOf[s.key]
    if (statusKey && !moduleStatus.value[statusKey]) keys.push(s.key)
  }
  return keys
})
// 超时栏目是否有数据（门控 TimeoutSection 首次加载）
const timeoutEnabled = computed(() => !!moduleStatus.value?.timeout)

// ── 导出定位参数（日报/月报二选一） ──
const exportLocate = computed<ReportExportParams>(() =>
  isMonthly.value && selectedDate.value
    ? { report_month: selectedDate.value.slice(0, 7) }
    : { report_date: selectedDate.value, time_slot: selectedSlot.value },
)

// ── 页面级导出全部（多 sheet） ──
const { exporting: exportingAll, exportModule: exportAllModules } = useReportExport()
function onExportAll(): void {
  void exportAllModules('all', exportLocate.value)
}

// ── 跳转聊天记录页（新标签页） ──
function jumpToChatRecord(roomid: string | null | undefined): void {
  if (!roomid || !selectedDate.value) {
    message.warning('缺少群信息，无法跳转')
    return
  }
  const { href } = router.resolve({ path: '/chat-records', query: { collect_date: selectedDate.value, roomid } })
  window.open(href, '_blank')
}

// ── 需求清单客户名 → 跳转超时会话清单并注入筛选 ──
const timeoutInjected = ref<{ keyword: string; seq: number } | null>(null)
let injectSeq = 0
function onJumpCustomer(name: string): void {
  timeoutInjected.value = { keyword: name, seq: ++injectSeq }
  selectSection('timeout')
  message.success(`已按客户「${name}」筛选超时会话清单`)
}

// ── 报告加载 ──
function resetModules(): void {
  moduleStatus.value = null
  overview.value = null; behavior.value = null; staffTimeliness.value = null; groupReplyStats.value = null
  customerVolume.value = null; requirement.value = null; demand.value = null; serviceQuality.value = null; productIssues.value = null
  minutes.value = null
  timeoutInjected.value = null
  resetSections()
}

async function reloadAll(): Promise<void> {
  if (!selectedDate.value) return
  if (reloading.value) return // 防重入：短时间重复点击/切换时仅执行一次
  reloading.value = true
  loadingBar.start()
  try {
    resetModules()
    moduleStatus.value = await getModuleStatus(selectedDate.value, selectedSlot.value).catch(() => null)
    // 默认栏目一览图 → 自动加载
    ensureLoaded('overview')
  } finally {
    reloading.value = false
    loadingBar.finish()
  }
}

// ── 日期加载 ──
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

// ── 月报日期加载 + 模式切换 ──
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

onMounted(() => {
  void loadDates().then(() => {
    if (!selectedDate.value && availableSlots.value.length === 0) message.info('暂无已生成的报告')
  })
})

// ── 分享推送 ──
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
    <!-- 顶部 日报/月报 Tab + 日期/月份选择 + 分享推送 + 导出全部 -->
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
            <n-button type="primary" ghost :loading="exportingAll" :disabled="!showReport || reloading" @click="onExportAll">导出全部</n-button>
            <n-button type="primary" ghost :loading="sharing" :disabled="!showReport || reloading" @click="onSharePush">分享推送（企微）</n-button>
          </n-space>
        </n-space>
      </n-space>
    </n-card>

    <n-empty v-if="isMonthly && !showReport" description="暂无已生成的月报" class="monthly-empty" />
    <div v-else-if="showReport" class="report-body">
      <!-- 左侧栏目导航 + 右侧内容区（切换带动画） -->
      <section-nav :sections="sections" :active="activeSection" :empty-keys="emptyKeys" @select="selectSection" />
      <section-stage :sections="sections" :active="activeSection">
        <template #overview>
          <overview-section :data="overview" :loading="loading.overview" :export-locate="exportLocate" />
        </template>
        <template #staff>
          <staff-timeliness-section :data="staffTimeliness" :loading="loading.staff" :is-monthly="isMonthly" :export-locate="exportLocate" />
        </template>
        <template #groupReply>
          <group-reply-stats-section :data="groupReplyStats" :loading="loading.groupReply" :is-monthly="isMonthly" :export-locate="exportLocate" />
        </template>
        <template #timeout>
          <timeout-section
            :active="activeSection === 'timeout'"
            :enabled="timeoutEnabled"
            :is-monthly="isMonthly"
            :report-date="selectedDate"
            :time-slot="selectedSlot"
            :injected="timeoutInjected"
            :export-locate="exportLocate"
            @jump-chat="jumpToChatRecord"
          />
        </template>
        <template #behavior>
          <behavior-section :data="behavior" :loading="loading.behavior" :export-locate="exportLocate" />
        </template>
        <template #requirement>
          <requirement-section
            :data="requirement"
            :loading="loading.requirement"
            :export-locate="exportLocate"
            @jump-customer="onJumpCustomer"
            @jump-chat="jumpToChatRecord"
          />
        </template>
        <template #demand>
          <demand-section :data="demand" :loading="loading.demand" :export-locate="exportLocate" />
        </template>
        <template #service>
          <service-quality-section :data="serviceQuality" :loading="loading.service" :export-locate="exportLocate" />
        </template>
        <template #product>
          <product-issues-section :data="productIssues" :loading="loading.product" :export-locate="exportLocate" @jump-chat="jumpToChatRecord" />
        </template>
        <template #volume>
          <customer-volume-section :data="customerVolume" :loading="loading.volume" :export-locate="exportLocate" />
        </template>
        <template #minutes>
          <minutes-section :data="minutes" :loading="loading.minutes" :is-monthly="isMonthly" :export-locate="exportLocate" />
        </template>
      </section-stage>
    </div>

    <n-empty v-else description="该日期报告尚未生成" style="padding: 60px 0" />
  </div>
</template>

<style scoped>
.chat-analysis-view { padding: 16px; }
.filter-card { margin-bottom: 16px; }
.filter-label { font-size: 14px; color: #333; }
.monthly-empty { padding: 60px 0; }

/* 左侧栏目导航 + 右侧内容区（窄屏导航自动收纳为横向，见 SectionNav 响应式） */
.report-body {
  display: flex;
  gap: 16px;
  align-items: stretch;
}
.report-body > :first-child { flex: 0 0 208px; }
</style>
