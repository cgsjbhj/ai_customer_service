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
  /** 群名关键词多选：群名包含任一即命中（spec: reply-timeout-rules「范围命中判定」） */
  room_keywords?: string[]
  /** 旧单值关键词（读兼容；保存由后端归一并回写, 前端编辑态置 undefined 防旧值复活） */
  room_keyword?: string
  /** 群负责人多选：所选负责人绑定的群全部命中（与关键词取并集） */
  owner_wx_ids?: string[]
  /** 生效时段：星期多选（1-7）+ 起止 HH:mm；start > end 表示跨零点（自起始日跨至次日）；缺省=全天候 */
  schedule?: { weekdays?: number[]; start?: string; end?: string }
  notify_wx_ids?: string[]
}

/**
 * 规则读入归一（spec: reply-timeout-rules「规则范围绑定存储契约」）：
 * 旧单值 room_keyword 并入 room_keywords（去重）, 集合字段独立拷贝防编辑串引用；
 * 编辑态剔除 room_keyword, 避免清空关键词后保存时旧值复活。
 */
export function normalizeTimeoutRule(r: TimeoutRule): TimeoutRule {
  const legacy = (r.room_keyword ?? '').trim()
  const merged = [...(r.room_keywords ?? [])]
  if (legacy && !merged.includes(legacy)) merged.push(legacy)
  return {
    ...r,
    type: r.type ?? 'normal',
    staff_wx_ids: [...(r.staff_wx_ids ?? [])],
    notify_wx_ids: r.notify_wx_ids ? [...r.notify_wx_ids] : undefined,
    room_keywords: merged,
    room_keyword: undefined,
    owner_wx_ids: [...(r.owner_wx_ids ?? [])],
    schedule: r.schedule ? { ...r.schedule, weekdays: [...(r.schedule.weekdays ?? [])] } : undefined,
  }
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
