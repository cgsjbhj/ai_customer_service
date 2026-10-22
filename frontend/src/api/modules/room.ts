import request from '@/api/request'

export interface RoomPublic {
  id: number
  roomid: string
  room_name: string | null
  owner_staff_id: number | null
  owner_wx_user_id: string | null
  owner_name: string | null
  is_active: boolean
  created_at: string
}

export interface RoomListRequest {
  keyword?: string
  has_owner?: boolean
  page?: number
  page_size?: number
}

export interface RoomListResponse {
  items: RoomPublic[]
  page: number
  page_size: number
  total: number
}

export interface RoomBindOwnerRequest {
  roomid: string
  owner_staff_id: number | null
}

export function listRooms(params: RoomListRequest = {}): Promise<RoomListResponse> {
  return request.post('/rooms/list', params) as unknown as Promise<RoomListResponse>
}

export function bindRoomOwner(data: RoomBindOwnerRequest): Promise<RoomPublic> {
  return request.post('/rooms/bind', data) as unknown as Promise<RoomPublic>
}

export function syncRooms(): Promise<{ inserted: number }> {
  return request.post('/rooms/sync', {}) as unknown as Promise<{ inserted: number }>
}

export interface RoomExportData {
  filename: string
  content_base64: string
}

export function exportRooms(): Promise<RoomExportData> {
  return request.post('/rooms/export', {}) as unknown as Promise<RoomExportData>
}

export interface RoomImportResult {
  total_rows: number
  renamed: number
  bound: number
  cleared: number
  unknown_roomids: string[]
  unknown_staff_ids: string[]
}

export function importRoomBindings(content_base64: string): Promise<RoomImportResult> {
  return request.post('/rooms/import', { content_base64 }) as unknown as Promise<RoomImportResult>
}

// ── 统一群绑定（群 ↔ 员工/部门，全量替换语义）──────────────────

export interface RoomBindingsSaveRequest {
  roomid: string
  staff_ids: number[]
  department_ids: number[]
}

export interface RoomBindingMemberPreview {
  staff_id: number
  staff_name: string
  wx_user_id: string
}

export interface RoomBindingItem {
  target_type: 'staff' | 'department'
  target_id: number
  target_name: string
  members: RoomBindingMemberPreview[]
}

export interface RoomBindingsData {
  roomid: string
  items: RoomBindingItem[]
}

export function getRoomBindings(roomid: string): Promise<RoomBindingsData> {
  return request.post('/rooms/bindings/get', { roomid }) as unknown as Promise<RoomBindingsData>
}

export function saveRoomBindings(data: RoomBindingsSaveRequest): Promise<RoomPublic> {
  return request.post('/rooms/bindings/save', data) as unknown as Promise<RoomPublic>
}

export function clearRoomBindings(roomid: string): Promise<RoomPublic> {
  return request.post('/rooms/bindings/clear', { roomid }) as unknown as Promise<RoomPublic>
}
