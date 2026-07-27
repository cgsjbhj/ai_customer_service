import request from '@/api/request'
import type { ChangePasswordRequest } from '@/api/modules/auth'
import type { RoleBrief } from '@/api/modules/role'

export interface UserBrief {
  id: number
  username: string
}

export interface UserPublic {
  id: number
  username: string
  nickname: string
  email: string | null
  is_active: boolean
  role_id: number | null
  role: RoleBrief | null
  created_at: string
}

export interface UserUpdate {
  email?: string | null
  role_id?: number | null
  is_active?: boolean
}

export interface UserListParams {
  page?: number
  page_size?: number
  keyword?: string
}

export function listUsers(params: UserListParams = {}): Promise<UserPublic[]> {
  return request.get('/users', { params }) as unknown as Promise<UserPublic[]>
}

export function updateUser(userId: number, data: UserUpdate): Promise<UserPublic> {
  return request.patch(`/users/${userId}`, data) as unknown as Promise<UserPublic>
}

export function setUserActive(userId: number, isActive: boolean): Promise<UserPublic> {
  return request.patch(`/users/${userId}/active`, undefined, {
    params: { is_active: isActive },
  }) as unknown as Promise<UserPublic>
}

export function deleteUser(userId: number): Promise<UserPublic> {
  return request.delete(`/users/${userId}`) as unknown as Promise<UserPublic>
}

export function resetUserPassword(
  userId: number,
  data: ChangePasswordRequest,
): Promise<UserPublic> {
  return request.post(`/users/${userId}/reset-password`, data) as unknown as Promise<UserPublic>
}
