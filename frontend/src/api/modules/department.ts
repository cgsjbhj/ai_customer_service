import request from '@/api/request'

export interface DepartmentPublic {
  id: number
  name: string
  code: string | null
  sort_order: number
  is_active: boolean
  created_at: string
}

export interface DepartmentCreate {
  name: string
  code?: string | null
  sort_order?: number
  is_active?: boolean
}

export interface DepartmentUpdate {
  id: number
  name?: string
  code?: string | null
  sort_order?: number
  is_active?: boolean
}

export interface DepartmentListRequest {
  keyword?: string
  is_active?: boolean
  page?: number
  page_size?: number
}

export interface DepartmentListResponse {
  items: DepartmentPublic[]
  page: number
  page_size: number
  total: number
}

export function listDepartments(params: DepartmentListRequest = {}): Promise<DepartmentListResponse> {
  return request.post('/departments/list', params) as unknown as Promise<DepartmentListResponse>
}

export function createDepartment(data: DepartmentCreate): Promise<DepartmentPublic> {
  return request.post('/departments/create', data) as unknown as Promise<DepartmentPublic>
}

export function updateDepartment(data: DepartmentUpdate): Promise<DepartmentPublic> {
  return request.post('/departments/update', data) as unknown as Promise<DepartmentPublic>
}

export function deleteDepartment(id: number): Promise<DepartmentPublic> {
  return request.post('/departments/delete', { id }) as unknown as Promise<DepartmentPublic>
}
