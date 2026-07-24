import type { AxiosError, AxiosResponse } from 'axios'
import axios from 'axios'
import { message } from '@/plugins/naive-ui'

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

const request = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL,
  timeout: 15_000,
  headers: { 'Content-Type': 'application/json' },
})

// 请求拦截器：注入 token 占位（从 localStorage 读取）
request.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('token')
    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }
    return config
  },
  (error) => Promise.reject(error),
)

// 响应拦截器：对齐后端 { code, msg, data } 契约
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
        localStorage.removeItem('token')
        setTimeout(() => {
          window.location.href = '/login'
        }, 1500)
      }
    } else if (error.request) {
      message.error('网络连接失败，请检查网络')
    }
    return Promise.reject(error)
  },
)

export default request
