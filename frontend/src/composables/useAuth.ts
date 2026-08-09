import { computed, ref } from 'vue'
import { getCurrentUser, login as loginApi, logout as logoutApi } from '@/api/modules/auth'
import type { LoginResponse } from '@/api/modules/auth'
import type { UserPublic } from '@/api/modules/user'
import { isTokenExpired } from '@/utils/jwt'

// token 在 localStorage 的 key, 与 src/api/request.ts 读取保持一致
const TOKEN_KEY = 'token'
const REFRESH_TOKEN_KEY = 'refresh_token'
const DEVICE_ID_KEY = 'device_id'

// 模块级单例状态: 跨组件共享同一份 token 与当前用户
const token = ref<string | null>(localStorage.getItem(TOKEN_KEY))
const refreshToken = ref<string | null>(localStorage.getItem(REFRESH_TOKEN_KEY))
const deviceId = ref<string | null>(localStorage.getItem(DEVICE_ID_KEY))
const user = ref<UserPublic | null>(null)

export function useAuth() {
  // 已登录判定: access 有效即 true; access 过期/缺失但 refresh 未过期也 true (允许进入, 由拦截器自动 refresh)。
  // 其余 (无 token / 双双过期) 为 false, 避免仅 access 残留时先进应用再被踢出造成闪屏。
  const isAuthenticated = computed(() => {
    const access = token.value
    if (access && !isTokenExpired(access)) return true
    const refresh = refreshToken.value
    if (refresh && !isTokenExpired(refresh)) return true
    return false
  })

  function applyAuth(
    accessToken: string,
    refreshTokenValue: string,
    deviceIdValue: string,
    userInfo: UserPublic,
  ): void {
    token.value = accessToken
    refreshToken.value = refreshTokenValue
    deviceId.value = deviceIdValue
    user.value = userInfo
    localStorage.setItem(TOKEN_KEY, accessToken)
    localStorage.setItem(REFRESH_TOKEN_KEY, refreshTokenValue)
    localStorage.setItem(DEVICE_ID_KEY, deviceIdValue)
  }

  function clearAuth(): void {
    token.value = null
    refreshToken.value = null
    deviceId.value = null
    user.value = null
    localStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(REFRESH_TOKEN_KEY)
    localStorage.removeItem(DEVICE_ID_KEY)
  }

  async function login(username: string, password: string): Promise<LoginResponse> {
    const res = await loginApi({ username, password })
    applyAuth(res.access_token, res.refresh_token, res.device_id, res.user)
    return res
  }

  // 登出闭环: 先调用后端吊销当前 device 会话 (refresh 立即失效), 无论成败都清本地三 key。
  // 吊销失败 (网络异常/会话已失效) 不阻塞本地登出。
  async function logout(): Promise<void> {
    try {
      await logoutApi()
    } catch {
      // 后端吊销失败不阻塞本地登出
    } finally {
      clearAuth()
    }
  }

  async function fetchUser(): Promise<UserPublic | null> {
    if (!token.value) {
      user.value = null
      return null
    }
    user.value = await getCurrentUser()
    return user.value
  }

  return {
    token,
    refreshToken,
    deviceId,
    user,
    isAuthenticated,
    login,
    logout,
    fetchUser,
    clearAuth,
  }
}
