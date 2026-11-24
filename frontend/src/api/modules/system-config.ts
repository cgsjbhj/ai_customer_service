/**
 * 控制中心动态配置 API（spec: system-config）
 * 超时提醒开关/阈值读写 + 日报超时统计独立配置（spec: chat-reply-timeout-metric）；后端值域 60-3600 秒。
 */
import request from '@/api/request'

export interface ReplyTimeoutConfig {
  enabled: boolean
  threshold_seconds: number
}

export interface ReplyTimeoutSaveRequest {
  enabled: boolean
  threshold_seconds: number
}

export interface ReportPushConfig {
  enabled: boolean
  receivers: string[]
}

export interface ReportPushSaveRequest {
  enabled: boolean
  receivers: string[]
}

/** 日报超时分档规则（与提醒规则同构, 无值班类型/通知对象；spec: chat-reply-timeout-metric「日报超时独立配置」） */
export interface ReportTimeoutRule {
  name: string
  staff_wx_ids: string[]
  threshold_seconds: number
  /** 群名关键词多选：群名包含任一即命中（并集口径） */
  room_keywords?: string[]
  /** 旧单值关键词（读兼容；保存由后端归一并回写, 前端编辑态置 undefined 防旧值复活） */
  room_keyword?: string
  /** 群负责人多选：所选负责人绑定的群全部命中（与关键词取并集） */
  owner_wx_ids?: string[]
  /** 生效时段：星期多选（1-7）+ 起止 HH:mm；start > end 表示跨零点（自起始日跨至次日）；缺省=全天候 */
  schedule?: { weekdays?: number[]; start?: string; end?: string }
}

export interface ReportTimeoutConfig {
  threshold_seconds: number
  rules: ReportTimeoutRule[]
}

export function getReplyTimeoutConfig(): Promise<ReplyTimeoutConfig> {
  return request.post('/system-configs/reply-timeout/get') as unknown as Promise<ReplyTimeoutConfig>
}

export function saveReplyTimeoutConfig(data: ReplyTimeoutSaveRequest): Promise<ReplyTimeoutConfig> {
  return request.post('/system-configs/reply-timeout/save', data) as unknown as Promise<ReplyTimeoutConfig>
}

export function getReportPushConfig(): Promise<ReportPushConfig> {
  return request.post('/system-configs/report-push/get') as unknown as Promise<ReportPushConfig>
}

export function saveReportPushConfig(data: ReportPushSaveRequest): Promise<ReportPushConfig> {
  return request.post('/system-configs/report-push/save', data) as unknown as Promise<ReportPushConfig>
}

export function getReportTimeoutConfig(): Promise<ReportTimeoutConfig> {
  return request.post('/system-configs/report-timeout/get') as unknown as Promise<ReportTimeoutConfig>
}

export function saveReportTimeoutThreshold(threshold_seconds: number): Promise<ReportTimeoutConfig> {
  return request.post('/system-configs/report-timeout/save', { threshold_seconds }) as unknown as Promise<ReportTimeoutConfig>
}

export function saveReportTimeoutRules(rules: ReportTimeoutRule[]): Promise<{ rules: ReportTimeoutRule[] }> {
  return request.post('/system-configs/report-timeout/rules/save', { rules }) as unknown as Promise<{
    rules: ReportTimeoutRule[]
  }>
}

/**
 * 日报超时规则读入归一（同提醒规则口径）：旧单值 room_keyword 并入 room_keywords（去重）,
 * 集合字段独立拷贝防编辑串引用；编辑态剔除 room_keyword, 避免清空关键词后保存时旧值复活。
 */
export function normalizeReportTimeoutRule(r: ReportTimeoutRule): ReportTimeoutRule {
  const legacy = (r.room_keyword ?? '').trim()
  const merged = [...(r.room_keywords ?? [])]
  if (legacy && !merged.includes(legacy)) merged.push(legacy)
  return {
    ...r,
    staff_wx_ids: [...(r.staff_wx_ids ?? [])],
    room_keywords: merged,
    room_keyword: undefined,
    owner_wx_ids: [...(r.owner_wx_ids ?? [])],
    schedule: r.schedule ? { ...r.schedule, weekdays: [...(r.schedule.weekdays ?? [])] } : undefined,
  }
}
