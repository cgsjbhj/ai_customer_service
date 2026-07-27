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

vi.mock('@/api/modules/auth', () => ({
  login: (params: any) => mockLoginApi(params),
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

describe('useAuth', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorageMock.clear()
  })

  it('should start with no token and no user', async () => {
    const { useAuth } = await import('@/composables/useAuth')
    const auth = useAuth()
    expect(auth.token.value).toBeNull()
    expect(auth.user.value).toBeNull()
    expect(auth.isAuthenticated.value).toBe(false)
  })

  it('should set token and user on login', async () => {
    const fakeUser = { id: 1, username: 'testuser', nickname: '测试', is_active: true }
    mockLoginApi.mockResolvedValueOnce({
      access_token: 'new-token-abc',
      user: fakeUser,
      token_type: 'bearer',
    })

    const { useAuth } = await import('@/composables/useAuth')
    const auth = useAuth()
    const result = await auth.login('testuser', 'password')

    expect(mockLoginApi).toHaveBeenCalledWith({ username: 'testuser', password: 'password' })
    expect(auth.token.value).toBe('new-token-abc')
    expect(auth.user.value).toEqual(fakeUser)
    expect(auth.isAuthenticated.value).toBe(true)
    expect(localStorageMock.setItem).toHaveBeenCalledWith('token', 'new-token-abc')
    expect(result.access_token).toBe('new-token-abc')
  })

  it('should clear state on logout', async () => {
    localStorageMock.setItem('token', 'some-token')
    const { useAuth } = await import('@/composables/useAuth')
    const auth = useAuth()
    auth.token.value = 'some-token'
    auth.user.value = { id: 1, username: 'test', nickname: 't', is_active: true }

    auth.logout()

    expect(auth.token.value).toBeNull()
    expect(auth.user.value).toBeNull()
    expect(auth.isAuthenticated.value).toBe(false)
    expect(localStorageMock.removeItem).toHaveBeenCalledWith('token')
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
})
