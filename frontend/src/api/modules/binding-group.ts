import request from '@/api/request'

export type BindingTimeSlot = 'day' | 'evening' | 'night' | 'all'
export type BindingMode = 'auto' | 'exclusive' | 'shared'

export interface BindingGroupMemberPublic {
  staff_id: number
  staff_name: string | null
  wx_user_id: string | null
}

export interface BindingGroupRoomPublic {
  roomid: string
  room_name: string | null
}

export interface BindingGroupPublic {
  id: number
  name: string
  time_slot: BindingTimeSlot
  mode: BindingMode
  is_active: boolean
  member_count: number
  room_count: number
  created_at: string
  updated_at: string
}

export interface BindingGroupDetail extends BindingGroupPublic {
  members: BindingGroupMemberPublic[]
  rooms: BindingGroupRoomPublic[]
}

export interface BindingGroupSaveRequest {
  id: number | null
  name: string
  time_slot: BindingTimeSlot
  mode: BindingMode
  is_active: boolean
  staff_ids: number[]
  roomids: string[]
}

export interface BindingGroupListRequest {
  keyword?: string
  time_slot?: BindingTimeSlot
  page?: number
  page_size?: number
}

export interface BindingGroupListResponse {
  items: BindingGroupPublic[]
  page: number
  page_size: number
  total: number
}

export function saveBindingGroup(data: BindingGroupSaveRequest): Promise<BindingGroupPublic> {
  return request.post('/binding-groups/save', data) as unknown as Promise<BindingGroupPublic>
}

export function listBindingGroups(params: BindingGroupListRequest = {}): Promise<BindingGroupListResponse> {
  return request.post('/binding-groups/list', params) as unknown as Promise<BindingGroupListResponse>
}

export function getBindingGroup(id: number): Promise<BindingGroupDetail> {
  return request.post('/binding-groups/get', { id }) as unknown as Promise<BindingGroupDetail>
}

export function deleteBindingGroup(id: number): Promise<{ id: number }> {
  return request.post('/binding-groups/delete', { id }) as unknown as Promise<{ id: number }>
}
