import type { AxiosError, AxiosResponse } from 'axios'
import axios from 'axios'
import { message } from '@/plugins/naive-ui'
import type { RefreshResponse } from '@/api/modules/auth'

// 后端统一响应契约：{ code, msg, data }（code===0 成功，1xxx 业务错误）
interface ApiResult<T = unknown> {
  code: number
  msg: string
  data: T
}

// 携带业务错误码的异常，供调用方按 code 分流
class BizError extends Error {
  readonly code: number
  constructor(message: string, code: number) {
    super(message)
    this.name = 'BizError'
    this.code = code
  }
}

// localStorage 键名，与 useAuth.ts 保持一致
const TOKEN_KEY = 'token'
const REFRESH_TOKEN_KEY = 'refresh_token'
const DEVICE_ID_KEY = 'device_id'

// 单飞 refresh：isRefreshing 防止并发 401 触发多个 refresh（轮换策略下重复 refresh 会自毁）
let isRefreshing = false
// 等待队列：refresh 进行期间到达的 401 请求，成功后用新 token 重放
let pendingQueue: Array<(token: string) => void> = []

const request = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL,
  timeout: 15_000,
  headers: { 'Content-Type': 'application/json' },
})

// 请求拦截器：注入 token 占位（从 localStorage 读取）
request.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem(TOKEN_KEY)
    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }
    return config
  },
  (error) => Promise.reject(error),
)

// 清空三 key 并跳转登录页。
// 用 router.push 替代 window.location.href: 避免整页刷新, 与 DefaultLayout 登出跳转风格一致, 且无 1.5s 延迟气泡悬停。
// 动态 import @/router: 该模块反向依赖 useAuth → api/auth → 本文件, 顶部 import 会构成循环依赖。
async function clearAuthAndRedirect(): Promise<void> {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(REFRESH_TOKEN_KEY)
  localStorage.removeItem(DEVICE_ID_KEY)
  try {
    const { default: router } = await import('@/router')
    await router.push('/login')
  } catch {
    // 导航失败 (如路由中断) 不阻塞, 本地会话已清理
  }
}

// 响应拦截器：对齐后端 { code, msg, data } 契约；401 自动续期 + 单飞去重
request.interceptors.response.use(
  (response: AxiosResponse<ApiResult>) => {
    const { code, msg, data } = response.data
    if (code === 0) {
      return data as AxiosResponse
    }
    const errorMsg = msg ?? '请求失败'
    message.error(errorMsg)
    return Promise.reject(new BizError(errorMsg, code))
  },
  (error: AxiosError<ApiResult>) => {
    const status = error.response?.status
    const config = error.config
    const url = config?.url ?? ''

    // /refresh 自身失败：不递归触发 refresh，交由单飞逻辑统一处理失败
    if (url.includes('/refresh')) {
      return Promise.reject(error)
    }

    // 401 且非登录端点 → 尝试自动续期
    if (status === 401 && !url.includes('/login')) {
      const refreshToken = localStorage.getItem(REFRESH_TOKEN_KEY)
      if (refreshToken) {
        // 当前请求入队，等待新 token 后重放
        const replayPromise = new Promise((resolve, reject) => {
          pendingQueue.push((token) => {
            if (!token || !config) {
              reject(error)
              return
            }
            const retryConfig = { ...config }
            retryConfig.headers.Authorization = `Bearer ${token}`
            resolve(request(retryConfig))
          })
        })

        // 单飞：仅第一个 401 发起 refresh
        if (!isRefreshing) {
          isRefreshing = true
          request
            .post('/refresh', { refresh_token: refreshToken })
            .then((data) => {
              const refreshData = data as unknown as RefreshResponse
              localStorage.setItem(TOKEN_KEY, refreshData.access_token)
              if (refreshData.refresh_token) {
                localStorage.setItem(REFRESH_TOKEN_KEY, refreshData.refresh_token)
              }
              isRefreshing = false
              // 用新 token 重放所有等待请求
              const queue = pendingQueue
              pendingQueue = []
              queue.forEach((cb) => cb(refreshData.access_token))
            })
            .catch(() => {
              isRefreshing = false
              const queue = pendingQueue
              pendingQueue = []
              queue.forEach((cb) => cb(''))
              message.error('登录已过期，请重新登录')
              clearAuthAndRedirect()
            })
        }
        return replayPromise
      }
      // 无 refresh_token → 落到通用 401 处理（提示 + 清 token + 跳登录）
    }

    if (typeof status === 'number') {
      const msgMap: Record<number, string> = {
        400: '请求参数错误',
        401: '未授权，请重新登录',
        403: '拒绝访问',
        404: '请求资源不存在',
        500: '服务器内部错误',
      }
      const data = error.response?.data
      message.error(data?.msg ?? msgMap[status] ?? `请求错误 (${status})`)
      // 401/403 时清除 token 并跳转登录页
      if (status === 401 || status === 403) {
        clearAuthAndRedirect()
      }
    } else if (error.request) {
      message.error('网络连接失败，请检查网络')
    }
    return Promise.reject(error)
  },
)

export default request
