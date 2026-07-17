import request from '@/api/request'

export interface WecomUserItem {
  id: number
  wx_user_id: string
  user_type: number // 1=机器人 2=员工 3=客户 4=未知
  group_name: string
  name: string
  group_id: number
  join_time: number // 13 位毫秒时间戳
  created_at: string
  updated_at: string
}

export interface WecomUserListResponse {
  items: WecomUserItem[]
  total: number
  page: number
  page_size: number
}

export interface WecomUserListParams {
  page: number
  page_size: number
  user_type?: number
  name?: string
  group_name?: string
  group_id?: number
}

export interface WecomUserUpdate {
  id: number
  user_type?: number
  name?: string
  group_id?: number
}

export interface DeleteReq {
  id: number
}

export async function listWecomUsers(params: WecomUserListParams): Promise<WecomUserListResponse> {
  return request.post('/wecom-user/list', params) as unknown as Promise<WecomUserListResponse>
}

export async function updateWecomUser(data: WecomUserUpdate): Promise<WecomUserItem> {
  return request.post('/wecom-user/update', data) as unknown as Promise<WecomUserItem>
}

export async function deleteWecomUser(data: DeleteReq): Promise<void> {
  return request.post('/wecom-user/delete', data) as unknown as Promise<void>
}
