/**
 * 超时提醒规则与记录 API（spec: reply-timeout-rules）
 */
import request from '@/api/request'

export interface TimeoutRule {
  name: string
  staff_wx_ids: string[]
  threshold_seconds: number
  room_keyword?: string
  schedule?: { weekdays?: number[]; start?: string; end?: string }
  notify_wx_ids?: string[]
}

export interface WhitelistEntry {
  word: string
  mode: 'contains' | 'exact'
}

export interface TimeoutRulesData {
  rules: TimeoutRule[]
  whitelist: WhitelistEntry[]
}

export interface TimeoutEventItem {
  id: number
  roomid: string
  room_name: string | null
  first_msgid: string
  first_at: number
  excerpt: string | null
  staff_wx_id: string
  staff_name: string | null
  rule_name: string
  threshold_seconds: number
  reminded_at: string
  status: 'pending_reply' | 'replied'
  replied_at: string | null
}

export interface TimeoutEventListData {
  items: TimeoutEventItem[]
  page: number
  page_size: number
  total: number
}

export function getTimeoutRules(): Promise<TimeoutRulesData> {
  return request.post('/system-configs/timeout-rules/get') as unknown as Promise<TimeoutRulesData>
}

export function saveTimeoutRules(data: TimeoutRulesData): Promise<TimeoutRulesData> {
  return request.post('/system-configs/timeout-rules/save', data) as unknown as Promise<TimeoutRulesData>
}

export function listTimeoutEvents(params: {
  keyword?: string
  staff_wx_id?: string
  status?: string
  page?: number
  page_size?: number
}): Promise<TimeoutEventListData> {
  return request.post('/reply-timeout/events', params) as unknown as Promise<TimeoutEventListData>
}

export interface AdminGroupConfig {
  enabled: boolean
  webhook_url: string
}

export function getAdminGroupConfig(): Promise<AdminGroupConfig> {
  return request.post('/system-configs/timeout-admin-group/get') as unknown as Promise<AdminGroupConfig>
}

export function saveAdminGroupConfig(data: AdminGroupConfig): Promise<AdminGroupConfig> {
  return request.post('/system-configs/timeout-admin-group/save', data) as unknown as Promise<AdminGroupConfig>
}
