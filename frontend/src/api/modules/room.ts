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
