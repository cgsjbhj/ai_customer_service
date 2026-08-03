import request from '@/api/request'

// ── 类型定义 ──────────────────────────────────────────────

export interface ChatMessageItem {
  msgid: string
  from_user: string
  from_user_name?: string | null
  msgtype: string
  content?: string | null
  sdkfileid?: string | null
  image_url?: string | null
  file_record_id?: number | null
  msgtime: string
  sender_type: number
}

export interface ChatRecordGroupItem {
  roomid: string
  room_name?: string | null
  message_count: number
  collect_date: string
}

export interface ListMessagesResponseData {
  roomid: string
  room_name?: string | null
  collect_date: string
  message_count: number
  messages: ChatMessageItem[]
  page: number
  page_size: number
}

export interface GroupListResponse {
  items: ChatRecordGroupItem[]
  page: number
  page_size: number
  total: number
}

// ── API 函数 ─────────────────────────────────────────────

/** 获取有数据的日期列表 */
export function listAvailableDates(): Promise<string[]> {
  return request.get('/chat-records/dates').then((res: any) => res ?? [])
}

/** 获取群聊列表（分页），可选按日期过滤 */
export function listGroups(
  collectDate?: string,
  page = 1,
  pageSize = 20,
): Promise<GroupListResponse> {
  const params: Record<string, any> = { page, page_size: pageSize }
  if (collectDate) params.collect_date = collectDate
  return request
    .get('/chat-records/groups', { params })
    .then((res: any) => res ?? { items: [], page: 1, page_size: 20, total: 0 })
}

/** 获取某天某个群的消息详情（分页） */
export function listMessages(
  collectDate: string,
  roomid: string,
  page = 1,
  pageSize = 50,
): Promise<ListMessagesResponseData> {
  return request
    .get('/chat-records/messages', {
      params: { collect_date: collectDate, roomid, page, page_size: pageSize },
    })
    .then((res: any) => res ?? { messages: [], page: 1, page_size: 50 })
}
