/**
 * useAuth composable 单元测试
 *
 * 测试策略:
 * - 使用 vi.mock 替换 API 模块
 * - 在独立作用域中调用 useAuth() 避免污染模块级单例
 */

import { describe, it, expect, vi, beforeEach } from 'vitest'

// 模拟 API 模块
const mockLoginApi = vi.fn()
const mockGetCurrentUser = vi.fn()
const mockLogoutApi = vi.fn()

vi.mock('@/api/modules/auth', () => ({
  login: (params: any) => mockLoginApi(params),
  logout: (params?: unknown) => mockLogoutApi(params),
  getCurrentUser: () => mockGetCurrentUser(),
}))

// 模拟 localStorage
const localStorageMock = (() => {
  let store: Record<string, string> = {}
  return {
    getItem: vi.fn((key: string) => store[key] ?? null),
    setItem: vi.fn((key: string, value: string) => {
      store[key] = value
    }),
    removeItem: vi.fn((key: string) => {
      delete store[key]
    }),
    clear: vi.fn(() => {
      store = {}
    }),
    get length() {
      return Object.keys(store).length
    },
    key: vi.fn((index: number) => Object.keys(store)[index] ?? null),
  }
})()
Object.defineProperty(globalThis, 'localStorage', { value: localStorageMock })

// 构造带 exp 的假 JWT (仅需 payload 可被 jwt.ts 解析), 用于 isAuthenticated 过期判定
function makeJwt(exp: number): string {
  const header = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }))
  const payload = btoa(JSON.stringify({ exp }))
  return `${header}.${payload}.signature`
}

const nowSec = () => Math.floor(Date.now() / 1000)

describe('useAuth', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    // resetModules: 让每个用例拿到全新的 useAuth 模块, 避免模块级单例跨用例泄漏。
    // 动态 import 在不重置 registry 时返回缓存模块, 无法真正隔离单例状态。
    vi.resetModules()
    localStorageMock.clear()
  })

  it('should start with no token and no user', async () => {
    const { useAuth } = await import('@/composables/useAuth')
    const auth = useAuth()
    expect(auth.token.value).toBeNull()
    expect(auth.user.value).toBeNull()
    expect(auth.isAuthenticated.value).toBe(false)
  })

  it('should set token, refresh token and device id on login', async () => {
    const fakeUser = { id: 1, username: 'testuser', nickname: '测试', is_active: true }
    const accessToken = makeJwt(nowSec() + 3600)
    const refreshTokenValue = makeJwt(nowSec() + 7 * 86400)
    mockLoginApi.mockResolvedValueOnce({
      access_token: accessToken,
      refresh_token: refreshTokenValue,
      device_id: 'device-abc',
      user: fakeUser,
      token_type: 'bearer',
    })

    const { useAuth } = await import('@/composables/useAuth')
    const auth = useAuth()
    const result = await auth.login('testuser', 'password')

    expect(mockLoginApi).toHaveBeenCalledWith({ username: 'testuser', password: 'password' })
    expect(auth.token.value).toBe(accessToken)
    expect(auth.refreshToken.value).toBe(refreshTokenValue)
    expect(auth.deviceId.value).toBe('device-abc')
    expect(auth.user.value).toEqual(fakeUser)
    expect(auth.isAuthenticated.value).toBe(true)
    expect(localStorageMock.setItem).toHaveBeenCalledWith('token', accessToken)
    expect(localStorageMock.setItem).toHaveBeenCalledWith('refresh_token', refreshTokenValue)
    expect(localStorageMock.setItem).toHaveBeenCalledWith('device_id', 'device-abc')
    expect(result.access_token).toBe(accessToken)
  })

  it('should call logout API then clear token, refresh token and device id', async () => {
    localStorageMock.setItem('token', 'some-token')
    localStorageMock.setItem('refresh_token', 'some-refresh')
    localStorageMock.setItem('device_id', 'some-device')
    mockLogoutApi.mockResolvedValueOnce(null)
    const { useAuth } = await import('@/composables/useAuth')
    const auth = useAuth()
    auth.token.value = 'some-token'
    auth.refreshToken.value = 'some-refresh'
    auth.deviceId.value = 'some-device'
    auth.user.value = { id: 1, username: 'test', nickname: 't', is_active: true }

    await auth.logout()

    expect(mockLogoutApi).toHaveBeenCalledOnce()
    expect(auth.token.value).toBeNull()
    expect(auth.refreshToken.value).toBeNull()
    expect(auth.deviceId.value).toBeNull()
    expect(auth.user.value).toBeNull()
    expect(auth.isAuthenticated.value).toBe(false)
    expect(localStorageMock.removeItem).toHaveBeenCalledWith('token')
    expect(localStorageMock.removeItem).toHaveBeenCalledWith('refresh_token')
    expect(localStorageMock.removeItem).toHaveBeenCalledWith('device_id')
  })

  it('should clear local auth state even when logout API fails', async () => {
    localStorageMock.setItem('token', 'some-token')
    localStorageMock.setItem('refresh_token', 'some-refresh')
    localStorageMock.setItem('device_id', 'some-device')
    mockLogoutApi.mockRejectedValueOnce(new Error('network error'))
    const { useAuth } = await import('@/composables/useAuth')
    const auth = useAuth()
    auth.token.value = 'some-token'
    auth.refreshToken.value = 'some-refresh'
    auth.deviceId.value = 'some-device'

    await auth.logout()

    expect(mockLogoutApi).toHaveBeenCalledOnce()
    expect(auth.token.value).toBeNull()
    expect(auth.refreshToken.value).toBeNull()
    expect(auth.deviceId.value).toBeNull()
  })

  it('should fetch user when token exists', async () => {
    const fakeUser = { id: 2, username: 'fetched', nickname: '已获取', is_active: true }
    mockGetCurrentUser.mockResolvedValueOnce(fakeUser)

    const { useAuth } = await import('@/composables/useAuth')
    const auth = useAuth()
    auth.token.value = 'valid-token'

    const user = await auth.fetchUser()
    expect(mockGetCurrentUser).toHaveBeenCalledOnce()
    expect(user).toEqual(fakeUser)
    expect(auth.user.value).toEqual(fakeUser)
  })

  it('should return null from fetchUser when no token', async () => {
    const { useAuth } = await import('@/composables/useAuth')
    const auth = useAuth()
    auth.token.value = null

    const user = await auth.fetchUser()
    expect(user).toBeNull()
    expect(mockGetCurrentUser).not.toHaveBeenCalled()
  })

  // ── isAuthenticated 过期判定 (m5) ──────────────────────────
  it('isAuthenticated true when access valid even if refresh expired', async () => {
    const { useAuth } = await import('@/composables/useAuth')
    const auth = useAuth()
    auth.token.value = makeJwt(nowSec() + 1800)
    auth.refreshToken.value = makeJwt(nowSec() - 3600)

    expect(auth.isAuthenticated.value).toBe(true)
  })

  it('isAuthenticated true when access expired but refresh valid (允许进入由拦截器自动 refresh)', async () => {
    const { useAuth } = await import('@/composables/useAuth')
    const auth = useAuth()
    auth.token.value = makeJwt(nowSec() - 3600)
    auth.refreshToken.value = makeJwt(nowSec() + 7 * 86400)

    expect(auth.isAuthenticated.value).toBe(true)
  })

  it('isAuthenticated true when access missing but refresh valid', async () => {
    const { useAuth } = await import('@/composables/useAuth')
    const auth = useAuth()
    auth.token.value = null
    auth.refreshToken.value = makeJwt(nowSec() + 7 * 86400)

    expect(auth.isAuthenticated.value).toBe(true)
  })

  it('isAuthenticated false when both access and refresh expired', async () => {
    const { useAuth } = await import('@/composables/useAuth')
    const auth = useAuth()
    auth.token.value = makeJwt(nowSec() - 7200)
    auth.refreshToken.value = makeJwt(nowSec() - 3600)

    expect(auth.isAuthenticated.value).toBe(false)
  })

  it('isAuthenticated false when no tokens', async () => {
    const { useAuth } = await import('@/composables/useAuth')
    const auth = useAuth()
    auth.token.value = null
    auth.refreshToken.value = null

    expect(auth.isAuthenticated.value).toBe(false)
  })
})
