import request from '@/api/request'

// ── 通用 ──────────────────────────────────────────────
export interface OverviewKpi {
  total_turns: number
  avg_reply_seconds: number
  answered_count: number
  timeout_count: number
  timeout_rate: number
  unanswered_count: number
  customer_count: number
  staff_count: number
  buckets?: Partial<Record<'under_1' | '1_5' | '5_15' | '15_30' | 'over_30' | 'unanswered', number>>
}

// ── 员工时效：独占轨 ──────────────────────────────────
// 细分回复时长分桶（0-5/5-10/10-15/15-30/30+ 分钟）计数
export interface ReplyTimeBuckets {
  under_5: number
  '5_10': number
  '10_15': number
  '15_30': number
  over_30: number
}
export interface StaffTimelinessItem {
  staff_id: number | null
  staff_name: string | null
  responder_wx_user_id?: string | null
  department_id?: number | null
  replied_room_count: number
  message_count: number
  avg_reply_seconds: number
  median_reply_seconds: number | null
  p90_reply_seconds: number | null
  reply_time_buckets?: Partial<ReplyTimeBuckets>
  timeout_count: number
  timeout_rate: number
  miss_count: number
}
export interface DepartmentTimelinessGroup {
  department_id: number
  department_name: string
  staffs: StaffTimelinessItem[]
}
export interface ExclusiveCoverage {
  total_event_count: number
  answered_count: number
  miss_count: number
  bot_event_count: number
  unmatched_staff_event_count: number
}
export interface ExclusiveTrack {
  coverage: ExclusiveCoverage
  departments: DepartmentTimelinessGroup[]
  /** 未分配部门员工不纳入双轨统计：后端恒为空，字段保留兼容历史报告 JSON */
  unassigned_department_staffs?: StaffTimelinessItem[]
}

// ── 员工时效：共享轨 ──────────────────────────────────
export interface SharedIndividualContrib {
  staff_id: number | null
  staff_name: string | null
  responder_wx_user_id?: string | null
  replied_room_count: number
  first_response_count: number
  message_count: number
  avg_reply_seconds: number
  median_reply_seconds: number | null
  p90_reply_seconds: number | null
  reply_time_buckets?: Partial<ReplyTimeBuckets>
  timeout_count: number
  timeout_rate: number
}
export interface SharedTeam {
  first_response_p50_seconds: number
  first_response_p90_seconds: number
  team_miss_count: number
  team_miss_rate: number
}
export interface SharedCoverage {
  total_event_count: number
  individual_contrib_count: number
  team_miss_count: number
  bot_event_count: number
  unmatched_staff_event_count: number
}
export interface SharedTrack {
  coverage: SharedCoverage
  team: SharedTeam
  individual_contrib: SharedIndividualContrib[]
}

// ── 员工时效：未匹配回复人 ────────────────────────────
export interface UnmatchedResponder {
  responder_wx_user_id: string
  replied_room_count: number
  reply_count: number
  message_count: number
}
export interface StaffTimelinessData {
  exclusive: ExclusiveTrack
  shared: SharedTrack
  unmatched_responders: UnmatchedResponder[]
}

// ── 客户咨询量 ────────────────────────────────────────
export interface CustomerVolumeItem {
  customer_wx_user_id: string
  customer_name: string | null
  turn_count: number
}
export interface CustomerVolumeData {
  items: CustomerVolumeItem[]
  generated_at?: string | null
}

// ── 行为数据 ──────────────────────────────────────────
export interface BehaviorData {
  customer_message_count?: number
  slot_distribution?: Record<string, { count: number; percent: number }>
  customer_active_layers?: { active: number; regular: number; lurker: number }
  at_service_count?: number
}

// ── 需求分析清单（按部门组归类的可排期需求）──────────────
export interface RequirementCustomerRef {
  customer_wx_user_id?: string | null
  customer_name?: string | null
  roomid?: string | null
  room_name?: string | null
}
export interface RequirementItem {
  issue_summary: string
  requirement: string
  priority: 'P1' | 'P2' | 'P3'
  module: string
  customers: RequirementCustomerRef[]
  evidence_message_ids: string[]
}
export interface RequirementGroup {
  group_name: string
  items: RequirementItem[]
}
export interface RequirementSummary {
  group_count: number
  item_count: number
  p1_count: number
  customer_count: number
}
export interface RequirementData {
  groups?: RequirementGroup[]
  summary?: RequirementSummary
}

// ── 诉求内容分析（按群负责人所属组别分组，2026-09 恢复）──
export interface DemandItemData {
  /** 诉求分类码（六类枚举） */
  category: string
  /** 诉求分类中文标签 */
  category_label: string
  title: string
  detail: string
  customer_name?: string | null
  roomid?: string | null
  room_name?: string | null
  /** 组别（群负责人所属部门；未绑定） */
  owner_group: string
  evidence_message_ids: string[]
}
export interface DemandGroupData {
  group_name: string
  items: DemandItemData[]
}
export interface DemandSummaryData {
  group_count: number
  item_count: number
  category_counts?: Record<string, number>
  unbound_count: number
}
export interface DemandTopicItem {
  topic: string
  count: number
  sample_question?: string | null
}
export interface DemandQuestionItem {
  question: string
  count: number
}
export interface DemandData {
  groups?: DemandGroupData[]
  topics?: DemandTopicItem[]
  top_questions?: DemandQuestionItem[]
  summary?: DemandSummaryData
}

// ── 服务效果 ──────────────────────────────────────────
export interface ServiceIssue {
  category: string
  description: string
  staff_name?: string | null
  evidence_message_ids: string[]
}
export interface ServiceQualityData {
  resolution_rate?: number | null
  closed_loop_count?: number
  unresolved_count?: number
  issues?: ServiceIssue[]
  script_shortcomings?: string[]
}

// ── 产品/活动问题 ─────────────────────────────────────
export interface ProductIssue {
  kind: string
  title: string
  detail: string
  severity: string
  evidence_message_ids: string[]
  // 来源群/客户（后端从证据反查回填；旧报告可能无此字段）
  customer_wx_user_id?: string | null
  customer_name?: string | null
  roomid?: string | null
  room_name?: string | null
}
export interface ProductIssuesData {
  items?: ProductIssue[]
}

// ── 实施/回访纪要（按实施组分块，day 槽承载；月报为整月条目无点评） ──
/** LLM 五段式点评（问题/方案、当日工作、老板视角、异常、提示；月报条目为 null） */
export interface MinutesComment {
  problem_solution: string
  today_work: string
  boss_view: string
  anomaly: string
  tip: string
}
/** 单条纪要条目（分节逐字摘录 + 来源元数据 + 点评） */
export interface MinutesItem {
  /** implementation / visit */
  type: string
  type_label: string
  /** 来源标识（wecom_group / 未来 crm_checkin 等） */
  source: string
  base_info: string
  today_work: string
  issues: string
  tomorrow_plan: string
  comment: MinutesComment | null
  room_name: string
  msgtime: number
  staff_name: string
  /** 同人同日同内容重复提交已合并 */
  dedup: boolean
}
export interface MinutesMember {
  staff_name: string
  wx_user_id: string
  items: MinutesItem[]
}
export interface MinutesGroup {
  group_id: number
  group_name: string
  members: MinutesMember[]
}
export interface MinutesZeroSubmission {
  group_id: number
  group_name: string
  staff_name: string
  wx_user_id: string
}
export interface MinutesStats {
  impl_count: number
  visit_count: number
  member_count: number
  zero_submission_members: MinutesZeroSubmission[]
}
export interface MinutesData {
  stats: MinutesStats
  groups: MinutesGroup[]
}

// ── 超时会话 ──────────────────────────────────────────
export interface TimeoutConversationItem {
  id: number
  report_date: string
  roomid: string
  room_name: string | null
  customer_wx_user_id: string
  customer_name: string | null
  question_msgid: string
  question_msgtime: number
  question_content: string | null
  reply_msgid: string | null
  reply_msgtime: number | null
  reply_duration_seconds: number | null
  responder_type: number | null
  staff_id: number | null
  staff_name: string | null
  department_id: number | null
  responsibility_mode: string | null
  is_timeout: boolean | null
}
export interface TimeoutConversationsResponse {
  items: TimeoutConversationItem[]
  page: number
  page_size: number
  total: number
}

// ── 超时清单服务端筛选（查询与导出共用） ────────────────
export interface TimeoutFilterParams {
  /** 关键字：客户名/群名/问题内容模糊匹配 */
  keyword?: string | null
  /** 回复人（员工名，精确匹配） */
  responder?: string | null
  /** 状态筛选：timeout=仅超时 / unanswered=仅未回复 */
  status?: 'timeout' | 'unanswered' | null
}

// ── 模块状态信号 ──────────────────────────────────────
export interface ModuleStatusData {
  overview: boolean
  behavior: boolean
  staff_timeliness: boolean
  customer_volume: boolean
  requirement: boolean
  demand: boolean
  service_quality: boolean
  product_issues: boolean
  timeout: boolean
  minutes: boolean
}

// ── 时段选项 ──────────────────────────────────────────
// month 为月报存储/展示槽（report_date=月末日期），不进入 SLOT_OPTIONS 日报时段下拉
export type TimeSlot = 'day' | 'evening' | 'night' | 'month'
export const SLOT_OPTIONS: { label: string; value: TimeSlot }[] = [
  { label: '白天 (09:00-18:30)', value: 'day' },
  { label: '晚间 (18:30-24:00)', value: 'evening' },
  { label: '凌晨 (00:00-09:00)', value: 'night' },
]

export interface ReportDateSlot {
  report_date: string
  time_slot: TimeSlot
}

// ── 月报日期 ──────────────────────────────────────────
export interface MonthlyReportDate {
  /** 月份标签 YYYY-MM */
  report_month: string
  /** 月报行的 report_date（= 该月最后一天，查询月报各模块时传该值 + time_slot='month'） */
  report_date: string
}

// ── 统一栏目导出 ──────────────────────────────────────
export type ExportModule =
  | 'all'
  | 'overview'
  | 'staff-timeliness'
  | 'group-reply-stats'
  | 'timeout'
  | 'behavior'
  | 'requirement'
  | 'demand'
  | 'service-quality'
  | 'product-issues'
  | 'customer-volume'
  | 'minutes'

/** 月报支持的导出栏目子集（无 LLM 栏目；纪要为纯算法解析条目，月报同样支持） */
export const MONTHLY_EXPORT_MODULES: ExportModule[] = [
  'all', 'overview', 'staff-timeliness', 'group-reply-stats', 'timeout', 'behavior', 'customer-volume', 'minutes',
]

export interface ReportExportParams {
  /** 报告日期 ISO（日报模式） */
  report_date?: string | null
  time_slot?: TimeSlot
  /** 报告月份 YYYY-MM（月报模式，与 report_date 二选一） */
  report_month?: string | null
  // 超时清单筛选（服务端）
  keyword?: string | null
  responder?: string | null
  status?: 'timeout' | 'unanswered' | null
  // 需求清单筛选（与客户端筛选同口径）
  group?: string | null
  priority?: 'P1' | 'P2' | 'P3' | null
  biz_module?: string | null
  // 诉求内容分析筛选（与客户端筛选同口径）
  demand_group?: string | null
  demand_category?: string | null
  // LLM/统计栏目筛选（与客户端筛选同口径）
  category?: string | null
  department?: string | null
  text?: string | null
}

export interface ReportExportData {
  filename: string
  content_base64: string
}

// ── API 函数 ──────────────────────────────────────────
export function listReportDateSlots(): Promise<ReportDateSlot[]> {
  return request.post('/chat-analysis/dates', {}) as unknown as Promise<ReportDateSlot[]>
}
export function getMonthlyReportDates(): Promise<MonthlyReportDate[]> {
  return request.post('/chat-analysis/monthly-dates', {}) as unknown as Promise<MonthlyReportDate[]>
}
export function getModuleStatus(report_date: string, time_slot: TimeSlot): Promise<ModuleStatusData> {
  return request.post('/chat-analysis/module-status', { report_date, time_slot }) as unknown as Promise<ModuleStatusData>
}
export function getOverview(report_date: string, time_slot: TimeSlot): Promise<OverviewKpi> {
  return request.post('/chat-analysis/overview', { report_date, time_slot }) as unknown as Promise<OverviewKpi>
}
export function getBehavior(report_date: string, time_slot: TimeSlot): Promise<BehaviorData> {
  return request.post('/chat-analysis/behavior', { report_date, time_slot }) as unknown as Promise<BehaviorData>
}
export function getStaffTimeliness(
  report_date: string, time_slot: TimeSlot, mode?: 'exclusive' | 'shared' | 'all'
): Promise<StaffTimelinessData> {
  return request.post('/chat-analysis/staff-timeliness', {
    report_date, time_slot, mode: mode ?? undefined,
  }) as unknown as Promise<StaffTimelinessData>
}
export function getCustomerVolume(report_date: string, time_slot: TimeSlot, top_n?: number): Promise<CustomerVolumeData> {
  return request.post('/chat-analysis/customer-volume', {
    report_date, time_slot, top_n: top_n ?? undefined,
  }) as unknown as Promise<CustomerVolumeData>
}
export function getRequirements(report_date: string, time_slot: TimeSlot): Promise<RequirementData> {
  return request.post('/chat-analysis/requirements', { report_date, time_slot }) as unknown as Promise<RequirementData>
}
export function getDemand(report_date: string, time_slot: TimeSlot): Promise<DemandData> {
  return request.post('/chat-analysis/demand', { report_date, time_slot }) as unknown as Promise<DemandData>
}
export function getServiceQuality(report_date: string, time_slot: TimeSlot): Promise<ServiceQualityData> {
  return request.post('/chat-analysis/service-quality', { report_date, time_slot }) as unknown as Promise<ServiceQualityData>
}
export function getProductIssues(report_date: string, time_slot: TimeSlot): Promise<ProductIssuesData> {
  return request.post('/chat-analysis/product-issues', { report_date, time_slot }) as unknown as Promise<ProductIssuesData>
}
export function getMinutes(report_date: string, time_slot: TimeSlot): Promise<MinutesData> {
  return request.post('/chat-analysis/minutes', { report_date, time_slot }) as unknown as Promise<MinutesData>
}
export function getTimeoutConversations(requestData: {
  report_date: string
  time_slot: TimeSlot
  page?: number
  page_size?: number
} & TimeoutFilterParams): Promise<TimeoutConversationsResponse> {
  return request.post('/chat-analysis/timeout-conversations', requestData) as unknown as Promise<TimeoutConversationsResponse>
}

// ── 月报超时会话清单（口径同日报，仅统计白天 09:00-18:30 时段） ──
export function getMonthlyTimeoutConversations(requestData: {
  report_month: string
  page?: number
  page_size?: number
} & TimeoutFilterParams): Promise<TimeoutConversationsResponse> {
  return request.post('/chat-analysis/monthly-timeout-conversations', requestData) as unknown as Promise<TimeoutConversationsResponse>
}

// ── 统一栏目导出（all=多 sheet 全量；筛选参数应用当前栏目筛选） ──
export function exportReportModule(module: ExportModule, params: ReportExportParams): Promise<ReportExportData> {
  return request.post('/chat-analysis/export', { module, ...params }) as unknown as Promise<ReportExportData>
}

// ── 员工群回复统计（全群口径，不区分绑定关系） ──────────
export interface GroupReplyStatsItem {
  responder_wx_user_id: string
  staff_name: string
  department_id?: number | null
  department_name?: string
  replied_room_count: number
  message_count: number
}
export interface GroupReplyStatsData {
  items: GroupReplyStatsItem[]
}
export function getGroupReplyStats(report_date: string, time_slot: TimeSlot): Promise<GroupReplyStatsData> {
  return request.post('/chat-analysis/group-reply-stats', { report_date, time_slot }) as unknown as Promise<GroupReplyStatsData>
}

// ── 报告分享（静态 HTML 链接 + 企微推送） ────────────────
export interface ReportShareData {
  share_url: string
  reused: boolean
}
export function shareReport(report_date: string, time_slot: TimeSlot): Promise<ReportShareData> {
  return request.post('/chat-analysis/share', { report_date, time_slot }) as unknown as Promise<ReportShareData>
}
export function pushReportShare(report_date: string, time_slot: TimeSlot): Promise<ReportShareData> {
  return request.post('/chat-analysis/share/push', { report_date, time_slot }) as unknown as Promise<ReportShareData>
}
