import request from '@/api/request'
import type { UserPublic } from '@/api/modules/user'

export interface LoginRequest {
  username: string
  password: string
}

export interface RegisterRequest {
  username: string
  nickname: string
  password: string
  registration_code: string
  email?: string | null
}

export interface LoginResponse {
  access_token: string
  token_type: string
  user: UserPublic
}

export interface ChangePasswordRequest {
  old_password?: string | null
  new_password: string
  confirm_password: string
}

export function login(data: LoginRequest): Promise<LoginResponse> {
  return request.post('/login', data) as unknown as Promise<LoginResponse>
}

export function register(data: RegisterRequest): Promise<UserPublic> {
  return request.post('/register', data) as unknown as Promise<UserPublic>
}

export function getCurrentUser(): Promise<UserPublic> {
  return request.get('/me') as unknown as Promise<UserPublic>
}

export function changePassword(data: ChangePasswordRequest): Promise<UserPublic> {
  return request.post('/change-password', data) as unknown as Promise<UserPublic>
}
