import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { decode, encode } from '@msgpack/msgpack'
import { useChatWs } from '@/composables/useChatWs'

// 捕获最新 WS 实例, 供测试断言发送内容与模拟服务端消息
let mockWs: MockWebSocket | null

class MockWebSocket {
  static OPEN = 1
  static CLOSED = 3
  readyState = 1
  binaryType = 'arraybuffer' as BinaryType
  onopen: ((ev: Event) => void) | null = null
  onmessage: ((ev: MessageEvent) => void) | null = null
  onclose: ((ev: CloseEvent) => void) | null = null
  onerror: ((ev: Event) => void) | null = null
  sent: Uint8Array[] = []
  closed = false
  constructor(public url: string) {
    // eslint-disable-next-line @typescript-eslint/no-this-alias
    const self = this
    mockWs = self
    setTimeout(() => self.onopen?.(new Event('open')), 0)
  }
  send(data: Uint8Array): void {
    this.sent.push(data)
  }
  close(): void {
    this.closed = true
    this.readyState = 3
    this.onclose?.(new CloseEvent('close'))
  }
  // 模拟服务端发送 msgpack 帧 (复制独立 ArrayBuffer, 避免 msgpack 池化 buffer 尾部垃圾干扰 decode)
  receive(msg: Record<string, unknown>): void {
    const u8 = encode(msg)
    const ab = new ArrayBuffer(u8.byteLength)
    new Uint8Array(ab).set(u8)
    this.onmessage?.({ data: ab } as MessageEvent)
  }
}

const flush = (): Promise<void> => new Promise((resolve) => setTimeout(resolve, 0))

// 构造带指定 exp (UNIX 秒) 的 JWT, 用于过期预检测试
function makeJwt(expSeconds: number): string {
  const b64url = (obj: unknown): string =>
    btoa(JSON.stringify(obj)).replace(/=/g, '').replace(/\+/g, '-').replace(/\//g, '_')
  return `${b64url({ alg: 'HS256', typ: 'JWT' })}.${b64url({ sub: '1', type: 'access', exp: expSeconds })}.sig`
}

describe('useChatWs', () => {
  beforeEach(() => {
    vi.stubGlobal('WebSocket', MockWebSocket)
    vi.stubEnv('VITE_WS_URL', 'ws://test/ws/chat')
    mockWs = null
    localStorage.clear()
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.unstubAllEnvs()
  })

  it('connect 后发送 auth 帧 (含 token 与协议版本)', async () => {
    const { connect } = useChatWs()
    connect('tok-123')
    await flush()
    expect(mockWs.sent.length).toBe(1)
    const sent = decode(mockWs.sent[0]) as { type: string; token: string; v: number }
    expect(sent.type).toBe('auth')
    expect(sent.token).toBe('tok-123')
    expect(sent.v).toBe(1)
  })

  it('收到 auth_ok 后 authenticated=true 并触发 onWelcome', async () => {
    const onWelcome = vi.fn()
    const { connect, authenticated } = useChatWs({ onWelcome })
    connect('tok')
    await flush()
    mockWs.receive({ type: 'auth', code: 0, msg: 'ok', data: { welcome: '你好' }, v: 1 })
    await flush()
    expect(authenticated.value).toBe(true)
    expect(onWelcome).toHaveBeenCalledWith('你好', undefined)
  })

  it('收到 auth 失败 (code!=0) 触发 onAuthFail 并关闭连接', async () => {
    const onAuthFail = vi.fn()
    const { connect, authenticated } = useChatWs({ onAuthFail })
    connect('bad')
    await flush()
    mockWs.receive({ type: 'auth', code: 1002, msg: '认证失败', data: null, v: 1 })
    await flush()
    expect(onAuthFail).toHaveBeenCalled()
    expect(authenticated.value).toBe(false)
  })

  it('sendMessage 发送 message 帧并返回 msg_id', async () => {
    const { connect, sendMessage } = useChatWs()
    connect('tok')
    await flush()
    mockWs.sent.length = 0
    const msgId = sendMessage('hello', 'agent1')
    expect(msgId).toBeTruthy()
    const sent = decode(mockWs.sent[0]) as {
      type: string
      content: string
      agent_id: string
      msg_id: string
    }
    expect(sent.type).toBe('message')
    expect(sent.content).toBe('hello')
    expect(sent.agent_id).toBe('agent1')
    expect(sent.msg_id).toBe(msgId)
  })

  it('收到 reply (code=0) 触发 onReply 携带 data (msg_id/session_id)', async () => {
    const onReply = vi.fn()
    const { connect, sendMessage } = useChatWs({ onReply })
    connect('tok')
    await flush()
    const msgId = sendMessage('hi')
    mockWs.receive({
      type: 'reply',
      code: 0,
      msg: 'ok',
      data: { msg_id: msgId, question: 'hi', answer: 'hey', session_id: 'sid-1' },
      v: 1,
    })
    await flush()
    expect(onReply).toHaveBeenCalledTimes(1)
    const reply = onReply.mock.calls[0][0]
    expect(reply.msg_id).toBe(msgId)
    expect(reply.answer).toBe('hey')
    expect(reply.session_id).toBe('sid-1')
  })

  it('收到 reply 错误 (code!=0) 触发 onError (code, msg, msgId)', async () => {
    const onError = vi.fn()
    const { connect, sendMessage } = useChatWs({ onError })
    connect('tok')
    await flush()
    const msgId = sendMessage('hi')
    mockWs.receive({ type: 'reply', code: 1000, msg: '系统繁忙', data: { msg_id: msgId }, v: 1 })
    await flush()
    expect(onError).toHaveBeenCalledWith(1000, '系统繁忙', msgId)
  })

  it('初次连接: authenticated=false 且 reconnecting=false', async () => {
    const { connect, authenticated, reconnecting } = useChatWs()
    connect('tok')
    await flush()
    expect(authenticated.value).toBe(false)
    expect(reconnecting.value).toBe(false)
  })

  it('已认证时 connect 重连: 保持 authenticated=true, reconnecting 经历 true→false', async () => {
    const { connect, authenticated, reconnecting } = useChatWs()
    connect('tok')
    await flush()
    // 模拟首次鉴权成功
    mockWs.receive({ type: 'auth', code: 0, msg: 'ok', data: { welcome: '你好' }, v: 1 })
    await flush()
    expect(authenticated.value).toBe(true)

    // 触发重连 (切换会话/Agent 场景)
    connect('tok')
    await flush()
    // 重连期间: authenticated 保持 true, reconnecting=true (UI 不闪欢迎屏)
    expect(authenticated.value).toBe(true)
    expect(reconnecting.value).toBe(true)

    // 鉴权成功后: reconnecting=false
    mockWs.receive({ type: 'auth', code: 0, msg: 'ok', data: { welcome: '你好' }, v: 1 })
    await flush()
    expect(reconnecting.value).toBe(false)
    expect(authenticated.value).toBe(true)
  })

  it('被动 onclose: authenticated=false 且 reconnecting=false', async () => {
    const { connect, authenticated, reconnecting } = useChatWs()
    connect('tok')
    await flush()
    mockWs.receive({ type: 'auth', code: 0, msg: 'ok', data: {}, v: 1 })
    await flush()
    expect(authenticated.value).toBe(true)

    // 模拟服务端主动断开
    mockWs.close()
    await flush()
    expect(authenticated.value).toBe(false)
    expect(reconnecting.value).toBe(false)
  })

  it('主动 disconnect: reconnecting 复位 (避免状态泄漏)', async () => {
    const { connect, disconnect, reconnecting, authenticated } = useChatWs()
    connect('tok')
    await flush()
    mockWs.receive({ type: 'auth', code: 0, msg: 'ok', data: {}, v: 1 })
    await flush()
    connect('tok') // 重连
    await flush()
    expect(reconnecting.value).toBe(true)

    disconnect()
    expect(reconnecting.value).toBe(false)
    expect(authenticated.value).toBe(false)
  })

  it('未传 token 且 access 已过期时, 先 refresh 再用新 token 握手', async () => {
    const expiredJwt = makeJwt(Math.floor(Date.now() / 1000) - 60)
    const getAccessToken = vi.fn().mockReturnValue(expiredJwt)
    const refreshAccessToken = vi.fn().mockResolvedValue('new-tok')
    const { connect } = useChatWs({ getAccessToken, refreshAccessToken })

    await connect()
    await flush()

    expect(refreshAccessToken).toHaveBeenCalledOnce()
    const sent = decode(mockWs!.sent[0]) as { type: string; token: string }
    expect(sent.type).toBe('auth')
    expect(sent.token).toBe('new-tok')
  })

  it('未传 token 且 access 未过期时, 直接用现有 token 握手 (不 refresh)', async () => {
    const freshJwt = makeJwt(Math.floor(Date.now() / 1000) + 3600)
    const getAccessToken = vi.fn().mockReturnValue(freshJwt)
    const refreshAccessToken = vi.fn()
    const { connect } = useChatWs({ getAccessToken, refreshAccessToken })

    await connect()
    await flush()

    expect(refreshAccessToken).not.toHaveBeenCalled()
    const sent = decode(mockWs!.sent[0]) as { type: string; token: string }
    expect(sent.token).toBe(freshJwt)
  })

  it('未传 token 且 refresh 失败返回 null 时, 触发 onAuthFail 且不建立连接', async () => {
    const expiredJwt = makeJwt(Math.floor(Date.now() / 1000) - 60)
    const onAuthFail = vi.fn()
    const getAccessToken = vi.fn().mockReturnValue(expiredJwt)
    const refreshAccessToken = vi.fn().mockResolvedValue(null)
    const { connect } = useChatWs({ getAccessToken, refreshAccessToken, onAuthFail })

    await connect()

    expect(onAuthFail).toHaveBeenCalled()
    expect(mockWs).toBeNull()
  })

  it('显式传入的 token 即使已过期也不触发 refresh (由调用方保证新鲜)', async () => {
    const expiredJwt = makeJwt(Math.floor(Date.now() / 1000) - 60)
    const refreshAccessToken = vi.fn()
    const { connect } = useChatWs({ refreshAccessToken })

    await connect(expiredJwt)
    await flush()

    expect(refreshAccessToken).not.toHaveBeenCalled()
    const sent = decode(mockWs!.sent[0]) as { type: string; token: string }
    expect(sent.token).toBe(expiredJwt)
  })
})
