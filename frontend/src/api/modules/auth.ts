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
  refresh_token: string
  device_id: string
  token_type: string
  user: UserPublic
}

export interface RefreshResponse {
  access_token: string
  refresh_token?: string
}

export interface ChangePasswordRequest {
  old_password?: string | null
  new_password: string
  confirm_password: string
}

export function login(data: LoginRequest): Promise<LoginResponse> {
  return request.post('/login', data) as unknown as Promise<LoginResponse>
}

export function refresh(refreshToken: string): Promise<RefreshResponse> {
  return request.post('/refresh', {
    refresh_token: refreshToken,
  }) as unknown as Promise<RefreshResponse>
}

export function logout(): Promise<null> {
  return request.post('/logout') as unknown as Promise<null>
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
