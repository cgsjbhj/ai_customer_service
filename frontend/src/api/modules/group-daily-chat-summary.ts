import request from '@/api/request'

export type RiskLevel = 'low' | 'medium' | 'high'

export interface SummaryEvidence {
  msgid: string
  from_user: string
  from_user_name?: string | null
  msgtype: string
  content?: string | null
  msgtime: string
  sender_type: number
}

export interface SummaryIssue {
  title: string
  detail: string
  priority: RiskLevel
  evidence_message_ids: string[]
}

export interface SummaryAction {
  action: string
  outcome: string
  evidence_message_ids: string[]
}

export interface SummaryFollowUp {
  item: string
  priority: RiskLevel
  evidence_message_ids: string[]
}

export interface SummaryRisk {
  description: string
  level: RiskLevel
  evidence_message_ids: string[]
}

export interface GroupDailySummaryContent {
  overview: string
  customer_issues: SummaryIssue[]
  service_actions: SummaryAction[]
  follow_ups: SummaryFollowUp[]
  risks: SummaryRisk[]
}

export interface GroupDailySummaryListItem {
  collect_date: string
  roomid: string
  room_name?: string | null
  source_message_count: number
  overview: string
  status: string
  highest_risk_level?: RiskLevel | null
  generated_at?: string | null
}

export interface GroupDailySummaryListResponse {
  items: GroupDailySummaryListItem[]
  page: number
  page_size: number
  total: number
}

export interface GroupDailySummaryDetail {
  collect_date: string
  roomid: string
  room_name?: string | null
  source_message_count: number
  generated_at?: string | null
  summary: GroupDailySummaryContent
  evidence: SummaryEvidence[]
}

export function listSummaryDates(): Promise<string[]> {
  return request.post('/chat-summaries/dates', {}) as unknown as Promise<string[]>
}

export function listSummaries(requestData: {
  collect_date?: string
  page: number
  page_size: number
}): Promise<GroupDailySummaryListResponse> {
  return request.post('/chat-summaries/list', requestData) as unknown as Promise<GroupDailySummaryListResponse>
}

export function getSummaryDetail(requestData: { collect_date: string; roomid: string }): Promise<GroupDailySummaryDetail> {
  return request.post('/chat-summaries/detail', requestData) as unknown as Promise<GroupDailySummaryDetail>
}
