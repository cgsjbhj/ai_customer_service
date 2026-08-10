/**
 * request.ts 401 自动续期（单飞 refresh）单元测试
 *
 * 测试策略:
 * - 使用 vi.mock 将 axios 替换为可控的假实例，拦截器仍走真实模块逻辑
 * - 通过控制假实例的 post（refresh 调用）与自身调用（重放原请求）来验证单飞与排队
 */

import { describe, it, expect, vi, beforeEach } from 'vitest'
import { message } from '@/plugins/naive-ui'

// 可控的假 axios 实例：interceptors 记录注册的拦截器，post/实例调用由测试控制
const mocks = vi.hoisted(() => {
  const handlers: {
    request: Array<(config: any) => any>
    response: Array<{ fulfilled: any; rejected: any }>
  } = {
    request: [],
    response: [],
  }
  const instance: any = vi.fn()
  instance.interceptors = {
    request: { use: (fn: any) => handlers.request.push(fn) },
    response: {
      use: (fn: any, err: any) => handlers.response.push({ fulfilled: fn, rejected: err }),
    },
  }
  instance.post = vi.fn()
  instance.request = vi.fn()
  instance.get = vi.fn()
  return { handlers, instance }
})

vi.mock('axios', () => ({
  default: { create: () => mocks.instance },
}))

vi.mock('@/plugins/naive-ui', () => ({
  message: { error: vi.fn() },
}))

// clearAuthAndRedirect 动态 import @/router 并调用 router.push('/login'), mock 以便断言
const mockRouterPush = vi.hoisted(() => vi.fn())
vi.mock('@/router', () => ({
  default: { push: mockRouterPush },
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

// 构造一个 401 的 AxiosError，携带请求 config（url + headers）
function make401Error(url: string): any {
  return {
    response: {
      status: 401,
      data: { code: 1001, msg: 'token 已过期', data: null },
      statusText: 'Unauthorized',
      headers: {},
      config: { url },
    },
    config: { url, method: 'get', headers: { Authorization: 'Bearer old-token' } },
    request: null,
    isAxiosError: true,
    toJSON: () => ({}),
    name: 'AxiosError',
    message: 'Request failed with status code 401',
  }
}

describe('request 401 自动续期', () => {
  let responseErrorInterceptor: (error: any) => Promise<any>

  beforeEach(async () => {
    vi.clearAllMocks()
    localStorageMock.clear()
    mocks.handlers.request.length = 0
    mocks.handlers.response.length = 0
    mocks.instance.mockReset()
    mocks.instance.post.mockReset()
    mocks.instance.request.mockReset()
    vi.resetModules()
    await import('@/api/request')
    responseErrorInterceptor = mocks.handlers.response[0].rejected
  })

  it('并发 3 个 401 → 只发 1 次 /refresh，3 个请求均用新 token 重放成功', async () => {
    localStorageMock.setItem('token', 'old-token')
    localStorageMock.setItem('refresh_token', 'refresh-token')
    localStorageMock.setItem('device_id', 'device-1')

    // refresh 接口返回新双 token
    mocks.instance.post.mockResolvedValue({
      access_token: 'new-token',
      refresh_token: 'new-refresh',
    })
    // 重放的原请求全部成功
    mocks.instance.mockResolvedValue({ id: 1 })

    const p1 = responseErrorInterceptor(make401Error('/api/a'))
    const p2 = responseErrorInterceptor(make401Error('/api/b'))
    const p3 = responseErrorInterceptor(make401Error('/api/c'))

    const results = await Promise.all([p1, p2, p3])

    expect(results).toEqual([{ id: 1 }, { id: 1 }, { id: 1 }])

    // 只发起一次 refresh
    expect(mocks.instance.post).toHaveBeenCalledTimes(1)
    expect(mocks.instance.post).toHaveBeenCalledWith('/refresh', {
      refresh_token: 'refresh-token',
    })

    // 三个请求都用新 token 重放
    expect(mocks.instance).toHaveBeenCalledTimes(3)
    const authorizationHeaders = mocks.instance.mock.calls.map(
      ([config]) => config.headers.Authorization,
    )
    expect(authorizationHeaders).toEqual([
      'Bearer new-token',
      'Bearer new-token',
      'Bearer new-token',
    ])

    // 本地 token 已更新
    expect(localStorageMock.getItem('token')).toBe('new-token')
    expect(localStorageMock.getItem('refresh_token')).toBe('new-refresh')
  })

  it('refresh 返回的新 access_token 会写入 localStorage（refresh_token 缺失时保留旧值）', async () => {
    localStorageMock.setItem('token', 'old-token')
    localStorageMock.setItem('refresh_token', 'refresh-token')
    localStorageMock.setItem('device_id', 'device-1')

    // 服务端只返回 access_token（极端场景）
    mocks.instance.post.mockResolvedValue({ access_token: 'new-token' })
    mocks.instance.mockResolvedValue({ ok: true })

    await responseErrorInterceptor(make401Error('/api/a'))

    expect(localStorageMock.getItem('token')).toBe('new-token')
    expect(localStorageMock.getItem('refresh_token')).toBe('refresh-token')
  })

  it('refresh 失败 → 清空三 key 并跳转登录', async () => {
    localStorageMock.setItem('token', 'old-token')
    localStorageMock.setItem('refresh_token', 'refresh-token')
    localStorageMock.setItem('device_id', 'device-1')

    mocks.instance.post.mockRejectedValue(new Error('refresh 401'))

    const err = make401Error('/api/a')
    await expect(responseErrorInterceptor(err)).rejects.toBe(err)

    // 仅发起一次 refresh
    expect(mocks.instance.post).toHaveBeenCalledTimes(1)
    // 三 key 全部清除
    expect(localStorageMock.getItem('token')).toBeNull()
    expect(localStorageMock.getItem('refresh_token')).toBeNull()
    expect(localStorageMock.getItem('device_id')).toBeNull()
    // 提示登录过期
    expect(message.error).toHaveBeenCalledWith('登录已过期，请重新登录')
    // 重放请求不会执行
    expect(mocks.instance).not.toHaveBeenCalled()
    // 跳转登录页 (router.push 替代 window.location.href)
    await vi.waitFor(() => expect(mockRouterPush).toHaveBeenCalledWith('/login'))
  })

  it('/refresh 自身 401 → 不递归触发 refresh', async () => {
    localStorageMock.setItem('token', 'old-token')
    localStorageMock.setItem('refresh_token', 'refresh-token')
    localStorageMock.setItem('device_id', 'device-1')

    const err = make401Error('/refresh')
    await expect(responseErrorInterceptor(err)).rejects.toBe(err)

    // 不会再次发起 refresh，也不会清除本地会话
    expect(mocks.instance.post).not.toHaveBeenCalled()
    expect(localStorageMock.getItem('token')).toBe('old-token')
    expect(localStorageMock.getItem('refresh_token')).toBe('refresh-token')
    expect(localStorageMock.getItem('device_id')).toBe('device-1')
  })

  it('无 refresh_token 时 401 → 走通用 401 处理，不发起 refresh', async () => {
    localStorageMock.setItem('token', 'old-token')

    const err = make401Error('/api/a')
    await expect(responseErrorInterceptor(err)).rejects.toBe(err)

    expect(mocks.instance.post).not.toHaveBeenCalled()
    expect(localStorageMock.getItem('token')).toBeNull()
    // 通用 401 处理同样走 router.push 跳转登录
    await vi.waitFor(() => expect(mockRouterPush).toHaveBeenCalledWith('/login'))
  })
})
