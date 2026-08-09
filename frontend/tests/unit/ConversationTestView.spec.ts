/**
 * ConversationTestView 请求序号防护测试
 *
 * 验证 fetchMessages / fetchConversations 的"过期响应丢弃"逻辑:
 * - 连续发起两次请求, 第一次 (慢) 后于第二次 (快) resolve
 * - 断言慢的过期响应被丢弃, 最终状态反映最新请求
 *
 * 策略: mount 组件, mock conversation API 用可控 resolve 的 Promise,
 * 通过组件实例代理直接读取响应式状态 (conversations / messages)。
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { NMessageProvider } from 'naive-ui'

// mock 控制器: 每次 getMessages/getConversations 返回一个独立可控的 Promise (deferred)
// 用队列保存每个 pending 的 resolver, 按调用顺序逐个 resolve, 支持并发请求各自独立
interface Deferred<T> {
  promise: Promise<T>
  resolve: (value: T) => void
}
function createDeferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void
  const promise = new Promise<T>((r) => {
    resolve = r
  })
  return { promise, resolve }
}

const messageDeferreds: Deferred<unknown[]>[] = []
const conversationDeferreds: Deferred<unknown[]>[] = []
const mockGetMessages = vi.fn(() => {
  const d = createDeferred<unknown[]>()
  messageDeferreds.push(d)
  return d.promise
})
const mockGetConversations = vi.fn(() => {
  const d = createDeferred<unknown[]>()
  conversationDeferreds.push(d)
  return d.promise
})

vi.mock('@/api/modules/conversation', () => ({
  getAgents: vi.fn().mockResolvedValue([]),
  getConversations: (data: unknown) => mockGetConversations(data),
  getMessages: (data: unknown) => mockGetMessages(data),
  deleteConversation: vi.fn(),
}))

// 构造未过期 JWT, 避免 wsConnect 触发 refresh→登出流程 (onMounted 会预检 access 过期)
function makeJwt(expSeconds: number): string {
  const b64url = (obj: unknown): string =>
    btoa(JSON.stringify(obj)).replace(/=/g, '').replace(/\+/g, '-').replace(/\//g, '_')
  return `${b64url({ alg: 'HS256', typ: 'JWT' })}.${b64url({ sub: '1', type: 'access', exp: expSeconds })}.sig`
}

// localStorage 存 token, 避免 wsConnect 真实建连
const localStorageMock = (() => {
  let store: Record<string, string> = {
    token: makeJwt(Math.floor(Date.now() / 1000) + 3600),
    refresh_token: 'rt-test',
    device_id: 'dev-test',
  }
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
  }
})()
Object.defineProperty(globalThis, 'localStorage', { value: localStorageMock, configurable: true })

// WebSocket 占位 (组件 onUnmounted 会 disconnect)
class NoopWebSocket {
  static OPEN = 1
  static CLOSED = 3
  readyState = 1
  binaryType = 'arraybuffer' as BinaryType
  onopen: ((ev: Event) => void) | null = null
  onmessage: ((ev: MessageEvent) => void) | null = null
  onclose: ((ev: CloseEvent) => void) | null = null
  onerror: ((ev: Event) => void) | null = null
  constructor(public url: string) {}
  send(): void {}
  close(): void {}
}

import ConversationTestView from '@/views/conversations/ConversationTestView.vue'

// <script setup> 组件的 setup 绑定通过 vm.$.setupState 访问 (vm 自身不暴露)
interface SetupState {
  conversations: unknown[]
  messages: unknown[]
  currentSessionId: string | null
  fetchConversations: () => Promise<void>
  fetchMessages: (sid: string) => Promise<void>
  handleSelectConversation: (sid: string) => Promise<void>
}

// 包一层 NMessageProvider, 满足 useMessage 注入前提
const Wrapper = defineComponent({
  components: { NMessageProvider, ConversationTestView },
  render() {
    return h(NMessageProvider, null, () => h(ConversationTestView))
  },
})

async function mountView() {
  const wrapper = mount(Wrapper)
  // onMounted 内会发起一次 fetchConversations (seq 自增), 先 resolve 掉避免污染后续测试队列
  await flushPromises()
  if (conversationDeferreds.length) {
    conversationDeferreds[0].resolve([])
  }
  await flushPromises()
  const view = wrapper.findComponent(ConversationTestView)
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const setup = view.vm.$.setupState as any
  return { wrapper, vm: setup as SetupState }
}

describe('ConversationTestView 请求序号防护', () => {
  beforeEach(() => {
    vi.stubGlobal('WebSocket', NoopWebSocket)
    mockGetMessages.mockClear()
    mockGetConversations.mockClear()
    messageDeferreds.length = 0
    conversationDeferreds.length = 0
  })
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('fetchConversations: 过期响应被丢弃, 最新响应被应用', async () => {
    const { wrapper, vm } = await mountView()
    const base = conversationDeferreds.length

    // 第一次请求 (慢, 会后 resolve)
    const p1 = vm.fetchConversations()
    // 第二次请求 (快, 先 resolve)
    const p2 = vm.fetchConversations()

    // 第二次 (队列最后一个) 先返回最新数据
    conversationDeferreds[base + 1].resolve([{ session_id: 'latest' }])
    await p2
    expect(vm.conversations).toEqual([{ session_id: 'latest' }])

    // 第一次 (队列倒数第二个) 后返回过期数据, 应被丢弃
    conversationDeferreds[base].resolve([{ session_id: 'stale' }])
    await p1
    await flushPromises()
    expect(vm.conversations).toEqual([{ session_id: 'latest' }])

    wrapper.unmount()
  })

  it('fetchMessages: 过期响应被丢弃, 最新响应被应用', async () => {
    const { wrapper, vm } = await mountView()
    const base = messageDeferreds.length

    // 第一次请求 (慢, 会话 A)
    const p1 = vm.fetchMessages('sessionA')
    // 第二次请求 (快, 会话 B)
    const p2 = vm.fetchMessages('sessionB')

    // 会话 B (队列最后一个) 先返回
    messageDeferreds[base + 1].resolve([{ question: 'B-msg' }])
    await p2
    expect(vm.messages).toEqual([{ question: 'B-msg' }])

    // 会话 A (队列倒数第二个) 后返回过期数据, 应被丢弃
    messageDeferreds[base].resolve([{ question: 'A-msg' }])
    await p1
    await flushPromises()
    expect(vm.messages).toEqual([{ question: 'B-msg' }])

    wrapper.unmount()
  })
})
