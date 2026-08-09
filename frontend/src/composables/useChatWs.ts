import { ref } from 'vue'
import { decode, encode } from '@msgpack/msgpack'
import type { MessagePair } from '@/api/modules/conversation'
import { isTokenExpired } from '@/utils/jwt'

// access_token 在 localStorage 的 key, 与 useAuth / request 保持一致
const TOKEN_KEY = 'token'

// 协议版本 (与后端 app/schemas/ws.py:WS_PROTOCOL_VERSION 对齐)
const WS_PROTOCOL_VERSION = 1

// 心跳间隔 (ms), 须小于服务端 90s 空闲超时
const PING_INTERVAL = 30_000

// 消息类型常量 (与后端 app/schemas/ws.py 对齐)
const MSG_TYPE = {
  AUTH: 'auth',
  MESSAGE: 'message',
  PING: 'ping',
  REPLY: 'reply',
  PONG: 'pong',
} as const

// 服务端统一响应信封 {type, code, msg, data, v}
interface WsEnvelope<T = unknown> {
  type: string
  code: number
  msg: string
  data: T
  v: number
}

// 鉴权成功 data
interface AuthOkData {
  welcome?: string
  session_id?: string
}

// reply 业务负载 (与后端 MessagePair 字段对齐, msg_id 配对, session_id 第2条起携带)
export interface WsReplyData extends MessagePair {
  msg_id: string
  session_id?: string
}

// useChatWs 选项 (回调由调用方注入, 解耦 UI 更新逻辑)
interface UseChatWsOptions {
  onWelcome?: (welcome: string, sessionId?: string) => void
  onReply?: (reply: WsReplyData) => void
  onError?: (code: number, msg: string, msgId?: string) => void
  onAuthFail?: () => void
  /** 获取当前 access_token (未显式传入 token 时使用); 默认读 localStorage['token'] */
  getAccessToken?: () => string | null
  /** 刷新 access_token: 过期时调用, 返回新 token (调用方需自行回写 localStorage); 失败返回 null */
  refreshAccessToken?: () => Promise<string | null>
}

// 默认 access_token 提供器: 从 localStorage 读取
function defaultGetAccessToken(): string | null {
  return localStorage.getItem(TOKEN_KEY)
}

/**
 * 构造 WebSocket URL: 优先 VITE_WS_URL, 否则从 VITE_API_BASE_URL / location 推导。
 * dev 配 VITE_WS_URL 直连后端 (绕过 vite HTTP 代理); prod 配绝对 wss 地址。
 */
function buildWsUrl(): string {
  const explicit = import.meta.env.VITE_WS_URL as string | undefined
  if (explicit) return explicit
  const base = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? ''
  if (/^https?:\/\//i.test(base)) {
    return base.replace(/^http/i, 'ws').replace(/\/$/, '') + '/ws/chat'
  }
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${proto}//${window.location.host}${base.replace(/\/$/, '')}/ws/chat`
}

// 生成短 msg_id (连接内唯一即可, 用于请求/回复配对)
function genMsgId(): string {
  return Math.random().toString(36).slice(2, 10)
}

/**
 * 对话 WebSocket 组合函数: 封装连接管理、msgpack 编解码、鉴权状态机、消息收发、心跳保活。
 */
export function useChatWs(options: UseChatWsOptions = {}) {
  const connected = ref(false)
  const authenticated = ref(false)
  // 重连标志: 已认证状态下重连时为 true, 鉴权成功后归零。用于 UI 区分"初次未认证"与"重连中"
  const reconnecting = ref(false)

  let ws: WebSocket | null = null
  let pingTimer: ReturnType<typeof setInterval> | null = null

  // 发送 msgpack 编码的消息字典
  function sendRaw(msg: Record<string, unknown>): void {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(encode(msg))
    }
  }

  function startHeartbeat(): void {
    stopHeartbeat()
    pingTimer = setInterval(
      () => sendRaw({ type: MSG_TYPE.PING, v: WS_PROTOCOL_VERSION }),
      PING_INTERVAL,
    )
  }

  function stopHeartbeat(): void {
    if (pingTimer) {
      clearInterval(pingTimer)
      pingTimer = null
    }
  }

  // 处理服务端统一信封
  function handleMessage(env: WsEnvelope): void {
    if (env.type === MSG_TYPE.AUTH) {
      if (env.code === 0) {
        authenticated.value = true
        reconnecting.value = false
        startHeartbeat()
        const data = (env.data ?? {}) as AuthOkData
        options.onWelcome?.(data.welcome ?? '', data.session_id)
      } else {
        options.onAuthFail?.()
        disconnect()
      }
      return
    }
    if (env.type === MSG_TYPE.REPLY) {
      if (env.code === 0) {
        options.onReply?.(env.data as WsReplyData)
      } else {
        const data = (env.data ?? {}) as { msg_id?: string }
        options.onError?.(env.code, env.msg, data.msg_id)
      }
      return
    }
    // PONG: 心跳响应, 无操作
  }

  // 实际建立 WS 连接并发起鉴权 (sessionId 可选, 携带则续聊历史会话)
  function openConnection(token: string, sessionId?: string): void {
    // 已认证状态下重连: 保留 authenticated (避免 UI 闪欢迎屏), 标记 reconnecting
    // 初次连接 (authenticated=false): 维持原逻辑, authenticated 仍为 false
    const keepAuth = authenticated.value === true
    disconnect(keepAuth)
    if (keepAuth) reconnecting.value = true
    ws = new WebSocket(buildWsUrl())
    ws.binaryType = 'arraybuffer'

    ws.onopen = () => {
      connected.value = true
      const authMsg: Record<string, unknown> = {
        type: MSG_TYPE.AUTH,
        token,
        v: WS_PROTOCOL_VERSION,
      }
      if (sessionId) authMsg.session_id = sessionId
      sendRaw(authMsg)
    }

    ws.onmessage = async (event) => {
      const env = decode(new Uint8Array(event.data as ArrayBuffer)) as WsEnvelope
      handleMessage(env)
    }

    ws.onclose = () => {
      connected.value = false
      authenticated.value = false
      reconnecting.value = false
      stopHeartbeat()
    }

    ws.onerror = () => {
      // 错误最终由 onclose 兜底处理
    }
  }

  // 连接并发起鉴权。token 可选: 省略时由 getAccessToken 解析, 过期则先 refresh 再连。
  // 显式传入的 token 视为已新鲜 (由调用方负责预检), 不做过期判断。
  async function connect(token?: string, sessionId?: string): Promise<void> {
    let accessToken = token ?? (options.getAccessToken ?? defaultGetAccessToken)() ?? null
    if (!accessToken) {
      options.onAuthFail?.()
      return
    }
    if (!token && isTokenExpired(accessToken)) {
      accessToken = options.refreshAccessToken ? await options.refreshAccessToken() : null
    }
    if (!accessToken) {
      options.onAuthFail?.()
      return
    }
    openConnection(accessToken, sessionId)
  }

  // 发送对话消息, 返回 msg_id (回复通过 onReply 异步到达, 按 msg_id 配对)
  function sendMessage(content: string, agentId?: string): string {
    const msgId = genMsgId()
    const msg: Record<string, unknown> = {
      type: MSG_TYPE.MESSAGE,
      content,
      msg_id: msgId,
      v: WS_PROTOCOL_VERSION,
    }
    if (agentId) msg.agent_id = agentId
    sendRaw(msg)
    return msgId
  }

  function disconnect(keepAuth = false): void {
    stopHeartbeat()
    if (ws) {
      ws.onclose = null
      ws.onerror = null
      ws.onmessage = null
      ws.close()
      ws = null
    }
    connected.value = false
    if (!keepAuth) authenticated.value = false
    // 主动断开一律复位 reconnecting, 避免状态泄漏
    reconnecting.value = false
  }

  return { connected, authenticated, reconnecting, connect, sendMessage, disconnect }
}
