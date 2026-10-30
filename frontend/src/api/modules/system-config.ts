/**
 * 控制中心动态配置 API（spec: system-config）
 * 超时提醒开关/阈值读写；后端值域 60-3600 秒。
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
