import request from '@/api/request'

// ── 通用 ──────────────────────────────────────────────
export interface BucketCounts {
  under_1: number
  '1_5': number
  '5_15': number
  '15_30': number
  over_30: number
  unanswered: number
}

export interface OverviewKpi {
  total_turns: number
  avg_reply_seconds: number
  unanswered_count: number
  customer_count: number
  staff_count: number
  buckets: BucketCounts
}

// ── 员工时效 ──────────────────────────────────────────
export interface StaffTimelinessItem {
  staff_id: number | null
  staff_name: string | null
  responder_wx_user_id?: string | null
  buckets: BucketCounts
  reply_count?: number
  message_count?: number
}
export interface DepartmentTimelinessGroup {
  department_id: number
  department_name: string
  staffs: StaffTimelinessItem[]
}
export interface StaffTimelinessCoverage {
  total_event_count: number
  assigned_staff_event_count: number
  unmatched_staff_event_count: number
  bot_event_count: number
  unanswered_event_count: number
}
export interface StaffTimelinessData {
  coverage: StaffTimelinessCoverage
  departments: DepartmentTimelinessGroup[]
  unassigned_department_staffs: StaffTimelinessItem[]
  unmatched_responders: StaffTimelinessItem[]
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

// ── 诉求内容 ──────────────────────────────────────────
export interface DemandTopic {
  topic: string
  count: number
  sample_question?: string | null
  evidence_message_ids: string[]
}
export interface DemandItem {
  category: string
  title: string
  detail: string
  evidence_message_ids: string[]
  // 来源群/客户（后端从证据反查回填；旧报告可能无此字段）
  customer_wx_user_id?: string | null
  customer_name?: string | null
  roomid?: string | null
  room_name?: string | null
}
export interface DemandData {
  topics?: DemandTopic[]
  demands?: DemandItem[]
  top_questions?: Array<{ question: string; count: number; evidence_message_ids: string[] }>
}

// ── 客户情绪 ──────────────────────────────────────────
export interface SentimentSummary {
  positive_count: number
  neutral_count: number
  negative_count: number
  high_intensity_negative: number
}
export interface SentimentItem {
  polarity: string
  intensity: string
  category: string
  target_staff_name?: string | null
  target_wx_user_id?: string | null
  content: string
  evidence_message_ids: string[]
}
export interface SentimentData {
  summary?: SentimentSummary
  items?: SentimentItem[]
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

// ── 社群风险 ──────────────────────────────────────────
export interface RiskEvent {
  kind: string
  description: string
  severity: string
  evidence_message_ids: string[]
}
export interface RiskData {
  group_atmosphere?: string
  items?: RiskEvent[]
}

// ── 客户分层 ──────────────────────────────────────────
export interface CustomerSegment {
  customer_wx_user_id: string
  customer_name?: string | null
  tag: string
  reason: string
  message_count: number
}
export interface SegmentationData {
  items?: CustomerSegment[]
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
  bucket: string
}
export interface TimeoutConversationsResponse {
  items: TimeoutConversationItem[]
  page: number
  page_size: number
  total: number
}

// ── 时段选项 ──────────────────────────────────────────
export type TimeSlot = 'day' | 'evening'
export const SLOT_OPTIONS: { label: string; value: TimeSlot }[] = [
  { label: '白天 (09:00-18:30)', value: 'day' },
  { label: '晚间 (18:30-24:00)', value: 'evening' },
]

export interface ReportDateSlot {
  report_date: string
  time_slot: TimeSlot
}

// ── API 函数 ──────────────────────────────────────────
export function listReportDateSlots(): Promise<ReportDateSlot[]> {
  return request.post('/chat-analysis/dates', {}) as unknown as Promise<ReportDateSlot[]>
}
export function getOverview(report_date: string, time_slot: TimeSlot): Promise<OverviewKpi> {
  return request.post('/chat-analysis/overview', { report_date, time_slot }) as unknown as Promise<OverviewKpi>
}
export function getBehavior(report_date: string, time_slot: TimeSlot): Promise<BehaviorData> {
  return request.post('/chat-analysis/behavior', { report_date, time_slot }) as unknown as Promise<BehaviorData>
}
export function getStaffTimeliness(
  report_date: string, time_slot: TimeSlot, department_id?: number | null
): Promise<StaffTimelinessData> {
  return request.post('/chat-analysis/staff-timeliness', {
    report_date, time_slot, department_id: department_id ?? undefined,
  }) as unknown as Promise<StaffTimelinessData>
}
export function getCustomerVolume(report_date: string, time_slot: TimeSlot, top_n?: number): Promise<CustomerVolumeData> {
  return request.post('/chat-analysis/customer-volume', {
    report_date, time_slot, top_n: top_n ?? undefined,
  }) as unknown as Promise<CustomerVolumeData>
}
export function getDemand(report_date: string, time_slot: TimeSlot): Promise<DemandData> {
  return request.post('/chat-analysis/demand', { report_date, time_slot }) as unknown as Promise<DemandData>
}
export function getSentiment(report_date: string, time_slot: TimeSlot): Promise<SentimentData> {
  return request.post('/chat-analysis/sentiment', { report_date, time_slot }) as unknown as Promise<SentimentData>
}
export function getServiceQuality(report_date: string, time_slot: TimeSlot): Promise<ServiceQualityData> {
  return request.post('/chat-analysis/service-quality', { report_date, time_slot }) as unknown as Promise<ServiceQualityData>
}
export function getProductIssues(report_date: string, time_slot: TimeSlot): Promise<ProductIssuesData> {
  return request.post('/chat-analysis/product-issues', { report_date, time_slot }) as unknown as Promise<ProductIssuesData>
}
export function getRisk(report_date: string, time_slot: TimeSlot): Promise<RiskData> {
  return request.post('/chat-analysis/risk', { report_date, time_slot }) as unknown as Promise<RiskData>
}
export function getSegmentation(report_date: string, time_slot: TimeSlot): Promise<SegmentationData> {
  return request.post('/chat-analysis/segmentation', { report_date, time_slot }) as unknown as Promise<SegmentationData>
}
export interface ReportMarkdown {
  markdown: string
  filename: string
}
export function getReportMarkdown(report_date: string, time_slot: TimeSlot): Promise<ReportMarkdown> {
  return request.post('/chat-analysis/markdown', { report_date, time_slot }) as unknown as Promise<ReportMarkdown>
}
export function getTimeoutConversations(requestData: {
  report_date: string
  time_slot: TimeSlot
  bucket_filter?: string[]
  page?: number
  page_size?: number
}): Promise<TimeoutConversationsResponse> {
  return request.post('/chat-analysis/timeout-conversations', requestData) as unknown as Promise<TimeoutConversationsResponse>
}

export interface TimeoutConversationExportData {
  filename: string
  content_base64: string
}
export function exportTimeoutConversations(requestData: {
  report_date: string
  time_slot: TimeSlot
  bucket_filter?: string[]
}): Promise<TimeoutConversationExportData> {
  return request.post('/chat-analysis/timeout-conversations/export', requestData) as unknown as Promise<TimeoutConversationExportData>
}
