<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  NButton,
  NCard,
  NCheckbox,
  NCheckboxGroup,
  NDrawer,
  NDrawerContent,
  NDynamicInput,
  NInput,
  NInputNumber,
  NRadioButton,
  NRadioGroup,
  NSelect,
  NSpace,
  NSwitch,
  NTag,
  NText,
} from 'naive-ui'
import type { SelectOption } from 'naive-ui'
import { message } from '@/plugins/naive-ui'
import {
  getReportPushConfig,
  getReportTimeoutConfig,
  getReplyTimeoutConfig,
  normalizeReportTimeoutRule,
  saveReportPushConfig,
  saveReportTimeoutRules,
  saveReportTimeoutThreshold,
  saveReplyTimeoutConfig,
} from '@/api/modules/system-config'
import type { ReportTimeoutRule } from '@/api/modules/system-config'
import { getBindingRules, getBindingSyncStatus, saveBindingMode, saveBindingRules } from '@/api/modules/binding-sync'
import type { BindingRule } from '@/api/modules/binding-sync'
import { getAdminGroupConfig, getTimeoutRules, normalizeTimeoutRule, saveAdminGroupConfig, saveTimeoutRules } from '@/api/modules/reply-timeout'
import type { TimeoutRule, WhitelistEntry } from '@/api/modules/reply-timeout'
import { listStaff } from '@/api/modules/staff'
import type { StaffPublic } from '@/api/modules/staff'
import { listRooms } from '@/api/modules/room'

// 控制中心（窄边界）：超时提醒/报告推送配置 + 绑定/员工管理入口聚合，不承载其他业务职能。
// 动效：卡片级联入场（motion-stagger），反馈走 message 离散 API。

const router = useRouter()
const loading = ref(false)
const saving = ref(false)
const enabled = ref(false)
// 阈值以分钟录入（存储/接口仍为秒，读取 round(sec/60) 展示、保存 ×60 提交）
const thresholdMinutes = ref(15)

// ── 报告推送（接收人走控制中心动态配置, 未配置回落环境变量） ──
const pushSaving = ref(false)
const pushEnabled = ref(false)
const pushReceivers = ref<string[]>([])
const staffList = ref<StaffPublic[]>([])

const staffOptions = computed<SelectOption[]>(
  () => staffList.value.map((s) => ({ label: `${s.name} (${s.wx_user_id})`, value: s.wx_user_id })) as SelectOption[],
)

async function loadStaff(): Promise<void> {
  const res = await listStaff({ page: 1, page_size: 1000, is_active: true })
  staffList.value = res.items
}

async function load(): Promise<void> {
  loading.value = true
  try {
    const config = await getReplyTimeoutConfig()
    enabled.value = config.enabled
    thresholdMinutes.value = Math.round(config.threshold_seconds / 60)
    const push = await getReportPushConfig()
    pushEnabled.value = push.enabled
    pushReceivers.value = push.receivers
    const rpt = await getReportTimeoutConfig()
    rptThresholdMinutes.value = Math.round(rpt.threshold_seconds / 60)
  } finally {
    loading.value = false
  }
}

async function onSave(): Promise<void> {
  saving.value = true
  try {
    const config = await saveReplyTimeoutConfig({
      enabled: enabled.value,
      threshold_seconds: thresholdMinutes.value * 60,
    })
    enabled.value = config.enabled
    thresholdMinutes.value = Math.round(config.threshold_seconds / 60)
    message.success('已保存，下一轮扫描生效')
  } catch {
    /* 错误已由拦截器弹窗 */
  } finally {
    saving.value = false
  }
}

async function onSavePush(): Promise<void> {
  pushSaving.value = true
  try {
    const config = await saveReportPushConfig({
      enabled: pushEnabled.value,
      receivers: pushReceivers.value,
    })
    pushEnabled.value = config.enabled
    pushReceivers.value = config.receivers
    message.success('已保存，下一轮推送生效')
  } catch {
    /* 错误已由拦截器弹窗 */
  } finally {
    pushSaving.value = false
  }
}

// ── 绑定自动维护（三档模式 + 待审入口, 规则/审核在「绑定变更审核」页） ──
const syncMode = ref<string>('review')
const syncModeSaving = ref(false)
const pendingCount = ref(0)

// ── 抽屉宽度（可拖拽调整，小屏不越过 90vw） ──
const drawerMaxWidth = computed(() => Math.min(1280, Math.floor(window.innerWidth * 0.9)))

// ── 超时规则与白名单（spec: reply-timeout-rules） ──
const trDrawerShow = ref(false)
const trDrawerWidth = ref(760)

// 群名关键词候选（抽屉打开时拉取一次群名列表；关键词多选可搜候选也可自由输入, 语义=群名包含任一即命中）
const roomNames = ref<string[]>([])

const roomNameOptions = computed(() => roomNames.value.map((n) => ({ label: n, value: n })))

async function loadRoomNames(): Promise<void> {
  if (roomNames.value.length) return
  const res = await listRooms({ page: 1, page_size: 1000 })
  roomNames.value = res.items.map((r) => r.room_name).filter((n): n is string => !!n)
}
const trLoading = ref(false)
const trSaving = ref(false)
const trRules = ref<TimeoutRule[]>([])
const trWhitelist = ref<WhitelistEntry[]>([])

function openTrDrawer(): void {
  trDrawerShow.value = true
  void loadRoomNames()
  if (!trRules.value.length && !trWhitelist.value.length) void loadTr()
}

async function loadTr(): Promise<void> {
  trLoading.value = true
  try {
    const res = await getTimeoutRules()
    // 类型/范围字段归一（旧数据无 type 视为普通, 旧单值关键词并入多选）+ 集合字段独立拷贝，避免编辑串引用
    trRules.value = res.rules.map(normalizeTimeoutRule)
    trWhitelist.value = res.whitelist.map((w) => ({ ...w }))
  } finally {
    trLoading.value = false
  }
}

function addTrRule(): void {
  trRules.value.push({ name: '', type: 'normal', staff_wx_ids: [], threshold_seconds: 300, room_keywords: [], owner_wx_ids: [] })
}

// ── 规则类型 / 生效时段编辑（spec: reply-timeout-duty-rule） ──
const trRuleTypeOptions = [
  { label: '普通', value: 'normal' },
  { label: '值班', value: 'duty' },
]
const weekdayOptions = [1, 2, 3, 4, 5, 6, 7].map((d) => ({
  label: ['周一', '周二', '周三', '周四', '周五', '周六', '周日'][d - 1],
  value: d,
}))

// 起止时间候选（HH:mm, 5 分钟步进, 可输入过滤）：下拉直选替代时间面板, 移动/批量配置更快
const timeOptions = (() => {
  const pad = (n: number) => String(n).padStart(2, '0')
  const list: { label: string; value: string }[] = []
  for (let h = 0; h < 24; h++) {
    for (let m = 0; m < 60; m += 5) {
      const text = `${pad(h)}:${pad(m)}`
      list.push({ label: text, value: text })
    }
  }
  return list
})()

function onRuleTypeChange(rule: TimeoutRule, value: string): void {
  rule.type = value as TimeoutRule['type']
  if (value === 'duty') {
    rule.staff_wx_ids = [] // 值班规则无负责人集合（提醒对象=值班对象, 不受绑定约束）
    if (!rule.notify_wx_ids) rule.notify_wx_ids = []
  } else {
    rule.notify_wx_ids = undefined
  }
}

// 限时生效结构（提醒规则与日报超时规则共用形态）
type SchedulableRule = { schedule?: { weekdays?: number[]; start?: string; end?: string } }

function toggleSchedule(rule: SchedulableRule): void {
  if (rule.schedule) {
    rule.schedule = undefined
  } else {
    rule.schedule = { weekdays: [1, 2, 3, 4, 5], start: '18:30', end: '09:00' }
  }
}

function applyWeekdayPreset(rule: SchedulableRule, preset: 'workday' | 'weekend' | 'all'): void {
  const map = { workday: [1, 2, 3, 4, 5], weekend: [6, 7], all: [1, 2, 3, 4, 5, 6, 7] } as const
  if (rule.schedule) rule.schedule.weekdays = [...map[preset]]
}

function isCrossMidnight(rule: SchedulableRule): boolean {
  const s = rule.schedule?.start
  const e = rule.schedule?.end
  return !!s && !!e && s > e
}

async function onSaveTr(): Promise<void> {
  // 值班对象必填前置校验（后端同口径整体拒绝, 前端拦截免一次往返）
  const badDuty = trRules.value.find((r) => r.type === 'duty' && !(r.notify_wx_ids ?? []).length)
  if (badDuty) {
    message.error(`值班规则「${badDuty.name || '未命名'}」需选择值班对象`)
    return
  }
  const badSchedule = trRules.value.find((r) => r.schedule && !(r.schedule.weekdays ?? []).length)
  if (badSchedule) {
    message.error(`规则「${badSchedule.name || '未命名'}」限时生效需勾选星期`)
    return
  }
  trSaving.value = true
  try {
    // 保存前重拉最新词库：保留抽屉打开期间由「超时记录页勾选沉淀」(source=timeout_record) 的新词条,
    // 避免本页旧快照整体替换时把勾选入池的词条覆盖丢失（页面编辑项优先, 沉淀词仅增量合并）
    const latest = await getTimeoutRules()
    const editing = new Set(trWhitelist.value.map((w) => (w.word ?? '').trim()))
    const missed = latest.whitelist.filter(
      (w) => (w.source ?? '') === 'timeout_record' && !editing.has((w.word ?? '').trim()),
    )
    const res = await saveTimeoutRules({ rules: trRules.value, whitelist: [...trWhitelist.value, ...missed] })
    message.success(`超时规则已保存（${res.rules.length} 条规则 + ${res.whitelist.length} 条白名单），热生效`)
  } catch {
    /* 错误已由拦截器弹窗 */
  } finally {
    trSaving.value = false
  }
}

function addWhitelistWord(): void {
  trWhitelist.value.push({ word: '', mode: 'exact' })
}

// ── 日报超时统计（spec: chat-reply-timeout-metric「日报超时独立配置」）──
// 与提醒配置完全独立：提醒的阈值是催办口径（到点催一催）, 日报超时是统计口径（多少分钟算超时）
const rptSaving = ref(false)
const rptThresholdMinutes = ref(15)
const rptDrawerShow = ref(false)
const rptDrawerWidth = ref(760)
const rptLoading = ref(false)
const rptRulesSaving = ref(false)
const rptRules = ref<ReportTimeoutRule[]>([])

async function onSaveRpt(): Promise<void> {
  rptSaving.value = true
  try {
    const config = await saveReportTimeoutThreshold(rptThresholdMinutes.value * 60)
    rptThresholdMinutes.value = Math.round(config.threshold_seconds / 60)
    message.success('已保存，下一时段报告生效')
  } catch {
    /* 错误已由拦截器弹窗 */
  } finally {
    rptSaving.value = false
  }
}

function openRptDrawer(): void {
  rptDrawerShow.value = true
  void loadRoomNames()
  if (!rptRules.value.length) void loadRptRules()
}

async function loadRptRules(): Promise<void> {
  rptLoading.value = true
  try {
    const res = await getReportTimeoutConfig()
    rptRules.value = res.rules.map(normalizeReportTimeoutRule)
  } finally {
    rptLoading.value = false
  }
}

function addRptRule(): void {
  rptRules.value.push({ name: '', staff_wx_ids: [], threshold_seconds: 900, room_keywords: [], owner_wx_ids: [] })
}

async function onSaveRptRules(): Promise<void> {
  // 时段星期前置校验（后端同口径整体拒绝, 前端拦截免一次往返）
  const badSchedule = rptRules.value.find((r) => r.schedule && !(r.schedule.weekdays ?? []).length)
  if (badSchedule) {
    message.error(`规则「${badSchedule.name || '未命名'}」限时生效需勾选星期`)
    return
  }
  rptRulesSaving.value = true
  try {
    const res = await saveReportTimeoutRules(rptRules.value)
    message.success(`日报超时规则已保存（${res.rules.length} 条），热生效`)
  } catch {
    /* 错误已由拦截器弹窗 */
  } finally {
    rptRulesSaving.value = false
  }
}

// ── 管理群推送（timeout-admin-group-push：本轮超时聚合一条 digest 推内部群） ──
const agEnabled = ref(false)
const agWebhookUrl = ref('')
const agSaving = ref(false)

async function loadAdminGroup(): Promise<void> {
  const config = await getAdminGroupConfig()
  agEnabled.value = config.enabled
  agWebhookUrl.value = config.webhook_url
}

async function onSaveAdminGroup(): Promise<void> {
  agSaving.value = true
  try {
    const config = await saveAdminGroupConfig({ enabled: agEnabled.value, webhook_url: agWebhookUrl.value })
    agEnabled.value = config.enabled
    agWebhookUrl.value = config.webhook_url
    message.success('管理群推送配置已保存，热生效')
  } catch {
    /* 错误已由拦截器弹窗 */
  } finally {
    agSaving.value = false
  }
}

// ── 绑定规则维护抽屉（新人/离职自助维护, 保存整体替换） ──
const rulesDrawerShow = ref(false)
const rulesDrawerWidth = ref(720)
const rulesLoading = ref(false)
const rulesSaving = ref(false)
const rulesIsDefault = ref(false)
const rules = ref<BindingRule[]>([])

const ruleTypeOptions = [
  { label: '括号代号', value: 'code' },
  { label: '群名前缀', value: 'prefix' },
  { label: '包含子串', value: 'contains' },
]

function openRulesDrawer(): void {
  rulesDrawerShow.value = true
  if (!rules.value.length) void loadRules()
}

async function loadRules(): Promise<void> {
  rulesLoading.value = true
  try {
    const res = await getBindingRules()
    rules.value = res.rules.map((r) => ({ type: r.type, pattern: r.pattern, staff: [...r.staff] }))
    rulesIsDefault.value = res.is_default
  } finally {
    rulesLoading.value = false
  }
}

function addRule(): void {
  rules.value.push({ type: 'code', pattern: '', staff: [] })
}

function removeRule(index: number): void {
  rules.value.splice(index, 1)
}

async function onSaveRules(): Promise<void> {
  rulesSaving.value = true
  try {
    const res = await saveBindingRules(rules.value)
    rulesIsDefault.value = res.is_default
    message.success(`规则已保存（${res.rules.length} 条），改名钩子即时生效、次日全量比对生效`)
  } catch {
    /* 错误已由拦截器弹窗 */
  } finally {
    rulesSaving.value = false
  }
}

async function loadSyncStatus(): Promise<void> {
  const s = await getBindingSyncStatus()
  syncMode.value = s.mode
  pendingCount.value = s.pending_count
}

async function onSaveMode(): Promise<void> {
  syncModeSaving.value = true
  try {
    const s = await saveBindingMode(syncMode.value)
    syncMode.value = s.mode
    message.success('已保存，热生效')
  } catch {
    /* 错误已由拦截器弹窗 */
  } finally {
    syncModeSaving.value = false
  }
}

onMounted(() => {
  void loadStaff()
  void load()
  void loadSyncStatus()
  void loadAdminGroup()
})
</script>

<template>
  <div class="console-view motion-stagger">
    <n-card title="超时回复提醒" :bordered="false" class="config-card" :loading="loading">
      <n-space vertical :size="14">
        <n-space align="center" :size="12">
          <n-text>提醒开关</n-text>
          <n-switch v-model:value="enabled" />
          <n-text depth="3">{{ enabled ? '开启：超时未回复将推送企微应用提醒' : '关闭：不产生任何提醒' }}</n-text>
        </n-space>
        <n-space align="center" :size="12">
          <n-text>超时阈值（分钟）</n-text>
          <n-input-number
            v-model:value="thresholdMinutes"
            :min="1"
            :max="60"
            :step="1"
            :precision="0"
            style="width: 160px"
          />
          <n-text depth="3">客户消息超过该时长未获有效回复即提醒（1-60 分钟）</n-text>
        </n-space>
        <!-- 提醒阈值仅是催办口径：不代表到点即超时（spec: chat-reply-timeout-metric「日报超时独立配置」） -->
        <n-text depth="3">该阈值与分档规则仅作用于催办提醒；日报超时统计口径在下方「日报超时统计」独立配置</n-text>
        <n-space align="center" :size="8">
          <n-button type="primary" :loading="saving" @click="onSave">保存</n-button>
          <n-button size="small" ghost @click="openTrDrawer">分档规则与白名单</n-button>
        </n-space>
      </n-space>
    </n-card>

    <!-- 日报超时统计（与提醒配置完全独立：提醒=催办口径, 日报超时=统计口径） -->
    <n-card title="日报超时统计" :bordered="false" class="config-card">
      <n-space vertical :size="14">
        <n-space align="center" :size="12">
          <n-text>超时阈值（分钟）</n-text>
          <n-input-number
            v-model:value="rptThresholdMinutes"
            :min="1"
            :max="60"
            :step="1"
            :precision="0"
            style="width: 160px"
          />
          <n-text depth="3">日报/月报「多少分钟算超时」的全局默认档（1-60 分钟，未配置回落 15 分钟）</n-text>
        </n-space>
        <n-text depth="3">
          与上方超时提醒相互独立：提醒的 10 分钟只是催办，不代表 10 分钟即超时；本处的阈值与分档规则决定日报超时统计口径
        </n-text>
        <n-space align="center" :size="8">
          <n-button type="primary" :loading="rptSaving" @click="onSaveRpt">保存</n-button>
          <n-button size="small" ghost @click="openRptDrawer">分档规则</n-button>
        </n-space>
      </n-space>
    </n-card>

    <n-card title="报告推送" :bordered="false" class="config-card">
      <n-space vertical :size="14">
        <n-space align="center" :size="12">
          <n-text>推送开关</n-text>
          <n-switch v-model:value="pushEnabled" />
          <n-text depth="3">{{ pushEnabled ? '开启：日报/月报分享链接按接收人推送' : '关闭：不推送' }}</n-text>
        </n-space>
        <n-space align="center" :size="12" style="width: 100%">
          <n-text>接收人</n-text>
          <n-select
            v-model:value="pushReceivers"
            multiple
            filterable
            clearable
            placeholder="选择接收人（在职员工，多选）"
            :options="staffOptions"
            style="min-width: 360px"
          />
        </n-space>
        <n-space>
          <n-button type="primary" :loading="pushSaving" @click="onSavePush">保存</n-button>
        </n-space>
      </n-space>
    </n-card>

    <n-card title="超时提醒·管理群推送" :bordered="false" class="config-card">
      <n-space vertical :size="14">
        <n-space align="center" :size="12">
          <n-text>推送开关</n-text>
          <n-switch v-model:value="agEnabled" />
          <n-text depth="3">开启后每轮超时提醒同步汇总一条 digest 到内部管理群（群机器人 webhook）</n-text>
        </n-space>
        <n-space align="center" :size="12" style="width: 100%">
          <n-text>Webhook 地址</n-text>
          <n-input
            v-model:value="agWebhookUrl"
            type="password"
            show-password-on="click"
            placeholder="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=..."
            style="min-width: 420px"
          />
        </n-space>
        <n-space>
          <n-button type="primary" :loading="agSaving" @click="onSaveAdminGroup">保存</n-button>
        </n-space>
      </n-space>
    </n-card>

    <n-card title="绑定自动维护" :bordered="false" class="config-card">
      <n-space vertical :size="14">
        <n-space align="center" :size="12">
          <n-text>维护模式</n-text>
          <n-radio-group v-model:value="syncMode">
            <n-radio-button value="off">关闭</n-radio-button>
            <n-radio-button value="review">审核制（推荐）</n-radio-button>
            <n-radio-button value="auto">全自动</n-radio-button>
          </n-radio-group>
          <n-text depth="3">off=不检查；review=检测只产待审提案；auto=高置信免审直改留痕</n-text>
        </n-space>
        <n-space align="center" :size="12">
          <n-text>待审提案</n-text>
          <n-tag :type="pendingCount > 0 ? 'warning' : 'success'" size="small" round>{{ pendingCount }}</n-tag>
          <n-button size="small" ghost type="primary" @click="router.push({ name: 'binding-sync-review' })">
            去审核
          </n-button>
          <n-button size="small" ghost @click="openRulesDrawer">维护规则</n-button>
          <n-text depth="3">群改名（交接）→ 代号推断 → 提案/跟随，规则经接口维护</n-text>
        </n-space>
        <n-space>
          <n-button type="primary" :loading="syncModeSaving" @click="onSaveMode">保存</n-button>
        </n-space>
      </n-space>
    </n-card>

    <n-card title="快捷入口" :bordered="false" class="config-card">
      <n-space :size="12">
        <n-button ghost type="primary" @click="router.push({ name: 'rooms' })">群绑定管理</n-button>
        <n-button ghost type="primary" @click="router.push({ name: 'staff' })">员工管理</n-button>
      </n-space>
    </n-card>
    <!-- 绑定规则维护抽屉 -->
    <n-drawer
      v-model:show="rulesDrawerShow"
      v-model:width="rulesDrawerWidth"
      resizable
      :min-width="480"
      :max-width="drawerMaxWidth"
      placement="right"
    >
      <n-drawer-content title="绑定推断规则" closable>
        <n-space vertical :size="12">
          <n-text depth="3">
            括号代号=群名（X）内单字/短码；前缀=群名开头（如【央厨）；包含=子串（如 AI录单*飞）。
            新人入职：员工管理注册后在此加代号规则；负责人支持多选（共担）。
          </n-text>
          <n-tag v-if="rulesIsDefault" type="info" size="small" round>
            当前为内置默认规则集，保存后由自定义规则接管
          </n-tag>
          <n-dynamic-input v-model:value="rules" :on-create="() => ({ type: 'code', pattern: '', staff: [] })">
            <template #default="{ value, index }">
              <div class="rule-row">
                <n-select v-model:value="value.type" :options="ruleTypeOptions" size="small" style="width: 110px" />
                <n-input v-model:value="value.pattern" size="small" placeholder="模式（如 乐 / 【央厨）" />
                <n-select
                  v-model:value="value.staff"
                  multiple
                  filterable
                  size="small"
                  placeholder="负责人（多选=共担）"
                  :options="staffOptions"
                />
                <n-button size="small" quaternary type="error" @click="removeRule(index)">删</n-button>
              </div>
            </template>
          </n-dynamic-input>
          <n-space>
            <n-button size="small" @click="addRule">添加规则</n-button>
            <n-button size="small" ghost :loading="rulesLoading" @click="loadRules">重新载入</n-button>
          </n-space>
        </n-space>
        <template #footer>
          <n-space>
            <n-button @click="rulesDrawerShow = false">取消</n-button>
            <n-button type="primary" :loading="rulesSaving" :disabled="rulesLoading" @click="onSaveRules">
              保存规则
            </n-button>
          </n-space>
        </template>
      </n-drawer-content>
    </n-drawer>

    <!-- 超时规则与白名单抽屉 -->
    <n-drawer
      v-model:show="trDrawerShow"
      v-model:width="trDrawerWidth"
      resizable
      :min-width="480"
      :max-width="drawerMaxWidth"
      placement="right"
    >
      <n-drawer-content title="超时分档规则与结束语白名单" closable>
        <n-space vertical :size="12">
          <n-text depth="3">
            每条规则 = 类型 × 阈值（可选范围绑定/生效时段）：普通 = 负责人档位（每人取最小阈值, 无命中回落默认档）；
            值班 = 生效时段内绑定群超时即提醒所选值班对象（不受群绑定约束, 如下班后/周末提醒值班号）。
            时段起止允许起>止（如 18:30→09:00 自起始日跨至次日）, 全部按北京时间判定。
            范围绑定 = 群名包含任一关键词、或为所选负责人绑定的群即命中（并集, 如关键词「央厨」+负责人「张三」= 央厨群和张三名下全部群）,
            均留空 = 全部群；关键词可多选（有群名候选, 也可自由输入）。
            白名单 = 客户消息命中后不开回合（预置"好的/OK/收到"等, 此处补充自定义）。
          </n-text>
          <n-text strong>分档规则</n-text>
          <!-- 卡片式规则编辑：一行一职责（类型/名称 → 人员/阈值/关键词 → 时段）, 选择器随抽屉宽度自适应拉伸 -->
          <div v-for="(rule, i) in trRules" :key="i" class="tr-rule-card">
            <div class="tr-rule-line">
              <n-select
                :value="rule.type ?? 'normal'"
                size="small"
                :options="trRuleTypeOptions"
                style="width: 86px"
                @update:value="(v: string) => onRuleTypeChange(rule, v)"
              />
              <n-input v-model:value="rule.name" class="grow" size="small" placeholder="规则名（如 陆羽-5分钟 / 夜间值班）" />
              <n-checkbox size="small" :checked="!!rule.schedule" @update:checked="() => toggleSchedule(rule)">限时生效</n-checkbox>
              <n-button size="small" quaternary type="error" @click="trRules.splice(i, 1)">删</n-button>
            </div>
            <div class="tr-rule-line">
              <!-- 类型条件渲染：普通=负责人多选；值班=值班对象多选（不受群绑定约束） -->
              <n-select
                v-if="(rule.type ?? 'normal') === 'normal'"
                v-model:value="rule.staff_wx_ids"
                class="grow"
                multiple
                filterable
                size="small"
                placeholder="负责人（多选）"
                :options="staffOptions"
              />
              <n-select
                v-else
                v-model:value="rule.notify_wx_ids"
                class="grow"
                multiple
                filterable
                size="small"
                placeholder="值班对象（多选, 必填）"
                :options="staffOptions"
              />
              <!-- 规则阈值分钟录入：对象契约仍存 threshold_seconds，输入层 ×60 换算 -->
              <n-input-number
                :value="rule.threshold_seconds ? Math.round(rule.threshold_seconds / 60) : 5"
                size="small"
                :min="1"
                :max="60"
                :step="1"
                :precision="0"
                style="width: 96px"
                @update:value="(v: number | null) => (rule.threshold_seconds = (v ?? 5) * 60)"
              />
            </div>
            <!-- 范围绑定（spec: reply-timeout-rules「范围命中判定」）：群名关键词多选 ∪ 群负责人多选（名下群全部命中） -->
            <div class="tr-rule-line">
              <n-select
                v-model:value="rule.room_keywords"
                class="grow"
                multiple
                filterable
                tag
                size="small"
                placeholder="群名关键词(多选可选, 如 央厨)"
                :options="roomNameOptions"
              />
              <n-select
                v-model:value="rule.owner_wx_ids"
                class="grow"
                multiple
                filterable
                size="small"
                placeholder="群负责人(多选, 名下群全部命中)"
                :options="staffOptions"
              />
            </div>
            <!-- 生效时段（spec: reply-timeout-duty-rule）：星期复选组 + 快捷键 + 起止时间下拉（支持跨零点） -->
            <div v-if="rule.schedule" class="tr-rule-line">
              <n-checkbox-group v-model:value="rule.schedule.weekdays">
                <n-checkbox v-for="d in weekdayOptions" :key="d.value" :value="d.value" size="small">
                  {{ d.label }}
                </n-checkbox>
              </n-checkbox-group>
              <n-button size="tiny" quaternary @click="applyWeekdayPreset(rule, 'workday')">工作日</n-button>
              <n-button size="tiny" quaternary @click="applyWeekdayPreset(rule, 'weekend')">周末</n-button>
              <n-button size="tiny" quaternary @click="applyWeekdayPreset(rule, 'all')">每天</n-button>
              <n-select
                v-model:value="rule.schedule.start"
                size="small"
                filterable
                :options="timeOptions"
                style="width: 96px"
                placeholder="开始"
              />
              <n-text depth="3">→</n-text>
              <n-select
                v-model:value="rule.schedule.end"
                size="small"
                filterable
                :options="timeOptions"
                style="width: 96px"
                placeholder="结束"
              />
              <n-tag v-if="isCrossMidnight(rule)" size="small" type="warning" :bordered="false">跨至次日</n-tag>
            </div>
          </div>
          <n-space>
            <n-button size="small" @click="addTrRule">添加规则</n-button>
            <n-button size="small" ghost :loading="trLoading" @click="loadTr">重新载入</n-button>
          </n-space>
          <n-text strong>自定义白名单</n-text>
          <div v-for="(w, i) in trWhitelist" :key="i" class="tr-wl-row">
            <n-input v-model:value="w.word" size="small" placeholder="关键词" />
            <n-select
              v-model:value="w.mode"
              size="small"
              :options="[
                { label: '完全匹配', value: 'exact' },
                { label: '包含', value: 'contains' },
              ]"
              style="width: 110px"
            />
            <n-button size="small" quaternary type="error" @click="trWhitelist.splice(i, 1)">删</n-button>
          </div>
          <n-button size="small" @click="addWhitelistWord">添加白名单词</n-button>
        </n-space>
        <template #footer>
          <n-space>
            <n-button @click="trDrawerShow = false">取消</n-button>
            <n-button type="primary" :loading="trSaving" :disabled="trLoading" @click="onSaveTr">保存</n-button>
          </n-space>
        </template>
      </n-drawer-content>
    </n-drawer>

    <!-- 日报超时分档规则抽屉（与提醒规则独立存储, 无值班类型/通知对象/白名单） -->
    <n-drawer
      v-model:show="rptDrawerShow"
      v-model:width="rptDrawerWidth"
      resizable
      :min-width="480"
      :max-width="drawerMaxWidth"
      placement="right"
    >
      <n-drawer-content title="日报超时分档规则" closable>
        <n-space vertical :size="12">
          <n-text depth="3">
            每条规则 = 负责人档位（每人取最小阈值, 无命中回落全局默认档），可选范围绑定与生效时段（按客户问题时间锚定, 北京时间）。
            与超时提醒的分档规则相互独立，调整互不影响。
          </n-text>
          <div v-for="(rule, i) in rptRules" :key="i" class="tr-rule-card">
            <div class="tr-rule-line">
              <n-input v-model:value="rule.name" class="grow" size="small" placeholder="规则名（如 客服组-30分钟档）" />
              <n-checkbox size="small" :checked="!!rule.schedule" @update:checked="() => toggleSchedule(rule)">
                限时生效
              </n-checkbox>
              <n-button size="small" quaternary type="error" @click="rptRules.splice(i, 1)">删</n-button>
            </div>
            <div class="tr-rule-line">
              <n-select
                v-model:value="rule.staff_wx_ids"
                class="grow"
                multiple
                filterable
                size="small"
                placeholder="负责人（多选）"
                :options="staffOptions"
              />
              <!-- 规则阈值分钟录入：对象契约仍存 threshold_seconds，输入层 ×60 换算 -->
              <n-input-number
                :value="rule.threshold_seconds ? Math.round(rule.threshold_seconds / 60) : 15"
                size="small"
                :min="1"
                :max="60"
                :step="1"
                :precision="0"
                style="width: 96px"
                @update:value="(v: number | null) => (rule.threshold_seconds = (v ?? 15) * 60)"
              />
            </div>
            <!-- 范围绑定：群名关键词多选 ∪ 群负责人多选（名下群全部命中）, 均留空 = 全部群 -->
            <div class="tr-rule-line">
              <n-select
                v-model:value="rule.room_keywords"
                class="grow"
                multiple
                filterable
                tag
                size="small"
                placeholder="群名关键词(多选可选, 如 央厨)"
                :options="roomNameOptions"
              />
              <n-select
                v-model:value="rule.owner_wx_ids"
                class="grow"
                multiple
                filterable
                size="small"
                placeholder="群负责人(多选, 名下群全部命中)"
                :options="staffOptions"
              />
            </div>
            <!-- 生效时段：星期复选组 + 快捷键 + 起止时间下拉（支持跨零点） -->
            <div v-if="rule.schedule" class="tr-rule-line">
              <n-checkbox-group v-model:value="rule.schedule.weekdays">
                <n-checkbox v-for="d in weekdayOptions" :key="d.value" :value="d.value" size="small">
                  {{ d.label }}
                </n-checkbox>
              </n-checkbox-group>
              <n-button size="tiny" quaternary @click="applyWeekdayPreset(rule, 'workday')">工作日</n-button>
              <n-button size="tiny" quaternary @click="applyWeekdayPreset(rule, 'weekend')">周末</n-button>
              <n-button size="tiny" quaternary @click="applyWeekdayPreset(rule, 'all')">每天</n-button>
              <n-select
                v-model:value="rule.schedule.start"
                size="small"
                filterable
                :options="timeOptions"
                style="width: 96px"
                placeholder="开始"
              />
              <n-text depth="3">→</n-text>
              <n-select
                v-model:value="rule.schedule.end"
                size="small"
                filterable
                :options="timeOptions"
                style="width: 96px"
                placeholder="结束"
              />
              <n-tag v-if="isCrossMidnight(rule)" size="small" type="warning" :bordered="false">跨至次日</n-tag>
            </div>
          </div>
          <n-space>
            <n-button size="small" @click="addRptRule">添加规则</n-button>
            <n-button size="small" ghost :loading="rptLoading" @click="loadRptRules">重新载入</n-button>
          </n-space>
        </n-space>
        <template #footer>
          <n-space>
            <n-button @click="rptDrawerShow = false">取消</n-button>
            <n-button type="primary" :loading="rptRulesSaving" :disabled="rptLoading" @click="onSaveRptRules">
              保存
            </n-button>
          </n-space>
        </template>
      </n-drawer-content>
    </n-drawer>
  </div>
</template>

<style scoped>
.console-view {
  padding: 16px;
}

.config-card {
  margin-bottom: 16px;
}

.tr-rule-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px;
  border: 1px solid rgba(128, 128, 128, 0.2);
  border-radius: 6px;
}

.tr-rule-line {
  display: flex;
  gap: 8px;
  align-items: center;
  flex-wrap: wrap;
}

/* 选择器随抽屉宽度自适应拉伸（有最小宽防挤压, 允许收窄换行） */
.grow {
  flex: 1 1 180px;
  min-width: 0;
}

.tr-wl-row {
  display: grid;
  grid-template-columns: 1fr 110px auto;
  gap: 6px;
  align-items: center;
}

.rule-row {
  display: grid;
  grid-template-columns: 110px 1fr 2fr auto;
  gap: 6px;
  align-items: center;
  width: 100%;
}
</style>
