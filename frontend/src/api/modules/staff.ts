import request from '@/api/request'

export interface StaffPublic {
  id: number
  wx_user_id: string
  name: string
  department_id: number | null
  department_name?: string | null
  is_active: boolean
  employee_no: string | null
  joined_at: string | null
  remark: string | null
  created_at: string
}

export interface StaffCreate {
  wx_user_id: string
  name: string
  department_id?: number | null
  is_active?: boolean
  employee_no?: string | null
  joined_at?: string | null
  remark?: string | null
}

export interface StaffUpdate {
  id: number
  wx_user_id?: string
  name?: string
  department_id?: number | null
  is_active?: boolean
  employee_no?: string | null
  joined_at?: string | null
  remark?: string | null
}

export interface StaffListRequest {
  keyword?: string
  department_id?: number
  is_active?: boolean
  page?: number
  page_size?: number
}

export interface StaffListResponse {
  items: StaffPublic[]
  page: number
  page_size: number
  total: number
}

export function listStaff(params: StaffListRequest = {}): Promise<StaffListResponse> {
  return request.post('/staff/list', params) as unknown as Promise<StaffListResponse>
}

export function createStaff(data: StaffCreate): Promise<StaffPublic> {
  return request.post('/staff/create', data) as unknown as Promise<StaffPublic>
}

export function updateStaff(data: StaffUpdate): Promise<StaffPublic> {
  return request.post('/staff/update', data) as unknown as Promise<StaffPublic>
}

export function deleteStaff(id: number): Promise<StaffPublic> {
  return request.post('/staff/delete', { id }) as unknown as Promise<StaffPublic>
}
