import request from '@/api/request'

/**
 * 实施组管理 API（spec: implementation-group）
 * 组 = 员工集合（可跨部门、一人可属多组），支撑实施/回访纪要的归属与分组展示。
 */

export interface ImplementationGroupMember {
  staff_id: number
  staff_name: string | null
  wx_user_id: string | null
}

export interface ImplementationGroupPublic {
  id: number
  name: string
  is_active: boolean
  created_at: string
  members: ImplementationGroupMember[]
}

export interface ImplementationGroupCreate {
  name: string
  is_active?: boolean
  /** 成员员工 ID 列表（可跨部门多选） */
  staff_ids?: number[]
}

export interface ImplementationGroupUpdate {
  id: number
  name?: string
  is_active?: boolean
  /** 提交即全量替换成员 */
  staff_ids?: number[]
}

export interface ImplementationGroupListRequest {
  keyword?: string
  is_active?: boolean
  page?: number
  page_size?: number
}

export interface ImplementationGroupListResponse {
  items: ImplementationGroupPublic[]
  page: number
  page_size: number
  total: number
}

export function listImplementationGroups(
  params: ImplementationGroupListRequest = {},
): Promise<ImplementationGroupListResponse> {
  return request.post('/implementation-groups/list', params) as unknown as Promise<ImplementationGroupListResponse>
}

export function createImplementationGroup(data: ImplementationGroupCreate): Promise<ImplementationGroupPublic> {
  return request.post('/implementation-groups/create', data) as unknown as Promise<ImplementationGroupPublic>
}

export function updateImplementationGroup(data: ImplementationGroupUpdate): Promise<ImplementationGroupPublic> {
  return request.post('/implementation-groups/update', data) as unknown as Promise<ImplementationGroupPublic>
}

export function deleteImplementationGroup(id: number): Promise<ImplementationGroupPublic> {
  return request.post('/implementation-groups/delete', { id }) as unknown as Promise<ImplementationGroupPublic>
}
