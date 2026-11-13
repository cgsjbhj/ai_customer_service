/**
 * 超时提醒规则与记录 API（spec: reply-timeout-rules）
 */
import request from '@/api/request'

export interface TimeoutRule {
  name: string
  /** 规则类型：normal=普通分档（负责人档位, 缺省兼容旧数据）；duty=值班规则（提醒对象不受绑定约束） */
  type?: 'normal' | 'duty'
  staff_wx_ids: string[]
  threshold_seconds: number
  room_keyword?: string
  /** 生效时段：星期多选（1-7）+ 起止 HH:mm；start > end 表示跨零点（自起始日跨至次日）；缺省=全天候 */
  schedule?: { weekdays?: number[]; start?: string; end?: string }
  notify_wx_ids?: string[]
}

export interface WhitelistEntry {
  word: string
  mode: 'contains' | 'exact'
  source?: string
}

export interface FilterWordsData {
  preset: string[]
  custom: WhitelistEntry[]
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

// ── 过滤词池（spec: timeout-filter-pool）：勾选入池 / 词库全量 / 删除自定义 ──

export function addFilterWord(word: string): Promise<{ word: string; added: boolean }> {
  return request.post('/reply-timeout/filter-word/add', { word }) as unknown as Promise<{
    word: string
    added: boolean
  }>
}

export function listFilterWords(): Promise<FilterWordsData> {
  return request.post('/reply-timeout/filter-word/list', {}) as unknown as Promise<FilterWordsData>
}

export function removeFilterWord(word: string): Promise<{ word: string; removed: boolean }> {
  return request.post('/reply-timeout/filter-word/remove', { word }) as unknown as Promise<{
    word: string
    removed: boolean
  }>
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
