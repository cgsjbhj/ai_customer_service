import { computed, ref } from 'vue'
import { getCurrentUser, login as loginApi } from '@/api/modules/auth'
import type { LoginResponse } from '@/api/modules/auth'
import type { UserPublic } from '@/api/modules/user'

// token 在 localStorage 的 key, 与 src/api/request.ts 读取保持一致
const TOKEN_KEY = 'token'

// 模块级单例状态: 跨组件共享同一份 token 与当前用户
const token = ref<string | null>(localStorage.getItem(TOKEN_KEY))
const user = ref<UserPublic | null>(null)

export function useAuth() {
  const isAuthenticated = computed(() => !!token.value)

  function applyAuth(accessToken: string, userInfo: UserPublic): void {
    token.value = accessToken
    user.value = userInfo
    localStorage.setItem(TOKEN_KEY, accessToken)
  }

  function clearAuth(): void {
    token.value = null
    user.value = null
    localStorage.removeItem(TOKEN_KEY)
  }

  async function login(username: string, password: string): Promise<LoginResponse> {
    const res = await loginApi({ username, password })
    applyAuth(res.access_token, res.user)
    return res
  }

  function logout(): void {
    clearAuth()
  }

  async function fetchUser(): Promise<UserPublic | null> {
    if (!token.value) {
      user.value = null
      return null
    }
    user.value = await getCurrentUser()
    return user.value
  }

  return { token, user, isAuthenticated, login, logout, fetchUser }
}
