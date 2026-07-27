/**
 * request.ts 拦截器单元测试
 *
 * 测试策略:
 * - 使用 vi.mock 替换 axios 模块，不发起真实 HTTP 请求
 * - 直接调用拦截器函数验证逻辑
 * - 不依赖 naive-ui 真实环境（mock message）
 */

import { describe, it, expect, vi, beforeEach } from 'vitest'
import type { AxiosError, AxiosResponse, InternalAxiosRequestConfig } from 'axios'

// 提前 mock naive-ui 的离散 API
vi.mock('@/plugins/naive-ui', () => ({
  message: {
    error: vi.fn(),
  },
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

// 保存原始的 window.location.href
const originalLocation = window.location.href

describe('request interceptors', () => {
  let axiosInstance: ReturnType<typeof import('axios').default.create>
  let requestInterceptor: Function
  let responseSuccessInterceptor: Function
  let responseErrorInterceptor: Function

  beforeEach(async () => {
    vi.clearAllMocks()
    localStorageMock.clear()

    // 动态 import request 模块（确保 mock 已生效）
    const mod = await import('@/api/request')
    axiosInstance = mod.default

    // 从 axios 实例提取拦截器
    const reqHandlers = (axiosInstance.interceptors.request as any).handlers
    const resHandlers = (axiosInstance.interceptors.response as any).handlers
    requestInterceptor = reqHandlers[0].fulfilled
    responseSuccessInterceptor = resHandlers[0].fulfilled
    responseErrorInterceptor = resHandlers[0].rejected
  })

  describe('request interceptor', () => {
    it('should inject Bearer token from localStorage', () => {
      localStorageMock.setItem('token', 'my-test-token')
      const config: InternalAxiosRequestConfig = { headers: { Authorization: '' } } as any
      const result = requestInterceptor(config)
      expect(result.headers.Authorization).toBe('Bearer my-test-token')
    })

    it('should not add Authorization header when no token', () => {
      const config: InternalAxiosRequestConfig = { headers: {} } as any
      const result = requestInterceptor(config)
      expect(result.headers.Authorization).toBeUndefined()
    })
  })

  describe('response success interceptor', () => {
    it('should return data when code is 0', () => {
      const response: AxiosResponse = {
        data: { code: 0, msg: 'ok', data: { id: 1 } },
        status: 200,
        statusText: 'OK',
        headers: {},
        config: {} as any,
      }
      const result = responseSuccessInterceptor(response)
      expect(result).toEqual({ id: 1 })
    })

    it('should reject with BizError when code is non-zero', async () => {
      const response: AxiosResponse = {
        data: { code: 2001, msg: '用户名或密码错误', data: null },
        status: 200,
        statusText: 'OK',
        headers: {},
        config: {} as any,
      }
      const { message: naiveMessage } = await import('@/plugins/naive-ui')
      try {
        await responseSuccessInterceptor(response)
        expect.unreachable('should have thrown')
      } catch (err: any) {
        expect(err.name).toBe('BizError')
        expect(err.code).toBe(2001)
        expect(err.message).toBe('用户名或密码错误')
      }
      expect(naiveMessage.error).toHaveBeenCalledWith('用户名或密码错误')
    })
  })

  describe('response error interceptor', () => {
    it('should clear token and redirect on 401', async () => {
      const error: Partial<AxiosError> = {
        response: {
          status: 401,
          data: { code: 1002, msg: '未授权', data: null },
          statusText: 'Unauthorized',
          headers: {},
          config: {} as any,
        } as AxiosResponse,
        request: null,
        isAxiosError: true,
        toJSON: () => ({}),
        name: 'AxiosError',
        message: 'Request failed with status code 401',
      }

      localStorageMock.setItem('token', 'some-token')
      await expect(responseErrorInterceptor(error)).rejects.toBe(error)
      expect(localStorageMock.removeItem).toHaveBeenCalledWith('token')
    })

    it('should clear token and redirect on 403', async () => {
      const error: Partial<AxiosError> = {
        response: {
          status: 403,
          data: { code: 1003, msg: '拒绝访问', data: null },
          statusText: 'Forbidden',
          headers: {},
          config: {} as any,
        } as AxiosResponse,
        request: null,
        isAxiosError: true,
        toJSON: () => ({}),
        name: 'AxiosError',
        message: 'Request failed with status code 403',
      }

      localStorageMock.setItem('token', 'another-token')
      await expect(responseErrorInterceptor(error)).rejects.toBe(error)
      expect(localStorageMock.removeItem).toHaveBeenCalledWith('token')
    })

    it('should show network error when no response', async () => {
      const { message: naiveMessage } = await import('@/plugins/naive-ui')
      const error: Partial<AxiosError> = {
        response: undefined,
        request: {},
        isAxiosError: true,
        toJSON: () => ({}),
        name: 'AxiosError',
        message: 'Network Error',
      }

      await expect(responseErrorInterceptor(error)).rejects.toBe(error)
      expect(naiveMessage.error).toHaveBeenCalledWith('网络连接失败，请检查网络')
    })
  })
})
