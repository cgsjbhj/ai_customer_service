import request from '@/api/request'

export interface RoleBrief {
  id: number
  name: string
  code: string
  is_admin: boolean
}

export interface RolePublic {
  id: number
  name: string
  code: string
  description: string | null
  created_at: string
}

export interface RoleCreate {
  name: string
  code: string
  description?: string | null
}

export interface RoleUpdate {
  name?: string
  description?: string | null
}

export interface RoleListParams {
  page?: number
  page_size?: number
  keyword?: string
}

export function listRoles(params: RoleListParams = {}): Promise<RolePublic[]> {
  return request.get('/roles', { params }) as unknown as Promise<RolePublic[]>
}

export function createRole(data: RoleCreate): Promise<RolePublic> {
  return request.post('/roles', data) as unknown as Promise<RolePublic>
}

export function updateRole(roleId: number, data: RoleUpdate): Promise<RolePublic> {
  return request.patch(`/roles/${roleId}`, data) as unknown as Promise<RolePublic>
}

export function deleteRole(roleId: number): Promise<RolePublic> {
  return request.delete(`/roles/${roleId}`) as unknown as Promise<RolePublic>
}
