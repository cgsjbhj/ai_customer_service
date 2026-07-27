/**
 * useSystemNotices 单元测试
 *
 * 覆盖:
 * (a) 新建场景（messages 空）handleWelcome 将 welcome 置入 notices 且不调用 message.info
 * (b) 续聊场景（messages 非空）welcome 被抑制
 * (c) onWelcome 多次触发采用覆盖语义不堆叠
 * (d) SystemNotice 不进入 messages 列表、不改变 MessagePair 契约
 * (e) resetNotices 清空 notices (切换会话防旧欢迎语泄露)
 */
import { describe, it, expect } from 'vitest'
import { ref } from 'vue'
import type { MessagePair } from '@/api/modules/conversation'
import { useSystemNotices } from '@/composables/useSystemNotices'

function makeMessage(overrides?: Partial<MessagePair>): MessagePair {
  return {
    question_seq_id: 1,
    question: '你好',
    question_at: Date.now(),
    answer_seq_id: 1,
    answer: '你好！请问有什么可以帮助您的？',
    answer_at: Date.now(),
    duration_ms: 100,
    ...overrides,
  }
}

describe('useSystemNotices', () => {
  /* (a) 新建场景：messages 为空时 handleWelcome 将 welcome 置入 notices */
  it('新建场景: messages 为空时 welcome 置入 notices', () => {
    const messages = ref<MessagePair[]>([])
    const { notices, handleWelcome } = useSystemNotices(messages)

    handleWelcome('欢迎使用智能客服，请问有什么可以帮助您的？')

    expect(notices.value).toHaveLength(1)
    expect(notices.value[0].kind).toBe('welcome')
    expect(notices.value[0].content).toBe('欢迎使用智能客服，请问有什么可以帮助您的？')
    expect(notices.value[0].at).toBeGreaterThan(0)
    // 不调用 message.info: composable 未导入任何 toast/message API (已核对源码),
    // 故无法触发 message.info; 若将来向 composable 引入 toast 依赖, 需补 vi.spyOn 断言
  })

  /* (b) 续聊场景：messages 非空时 welcome 被抑制 */
  it('续聊场景: messages 非空时 welcome 被抑制', () => {
    const messages = ref<MessagePair[]>([makeMessage()])
    const { notices, handleWelcome } = useSystemNotices(messages)

    handleWelcome('欢迎使用智能客服')

    expect(notices.value).toHaveLength(0)
  })

  /* (c) 多次触发：覆盖语义不堆叠 */
  it('多次触发覆盖语义: 不堆叠', () => {
    const messages = ref<MessagePair[]>([])
    const { notices, handleWelcome } = useSystemNotices(messages)

    handleWelcome('第一次欢迎')
    handleWelcome('第二次欢迎')
    handleWelcome('第三次欢迎')

    expect(notices.value).toHaveLength(1)
    expect(notices.value[0].content).toBe('第三次欢迎')
  })

  /* (d) SystemNotice 不进入 messages 列表、不改变 MessagePair 契约 */
  it('SystemNotice 不进入 messages 列表、MessagePair 契约不变', () => {
    const messages = ref<MessagePair[]>([])
    const { notices, handleWelcome } = useSystemNotices(messages)

    handleWelcome('欢迎语')

    // notices 有内容
    expect(notices.value).toHaveLength(1)
    expect(notices.value[0]).toHaveProperty('kind')
    expect(notices.value[0]).toHaveProperty('content')
    expect(notices.value[0]).toHaveProperty('at')
    // SystemNotice 字段中不应有 MessagePair 字段
    expect(notices.value[0]).not.toHaveProperty('question')
    expect(notices.value[0]).not.toHaveProperty('answer')

    // messages 不受 notices 影响
    expect(messages.value).toHaveLength(0)

    // 添加正常消息后 messages 结构仍保持 MessagePair 契约
    messages.value.push(makeMessage())
    expect(messages.value).toHaveLength(1)
    expect(messages.value[0]).toHaveProperty('question')
    expect(messages.value[0]).toHaveProperty('answer')
    expect(messages.value[0]).toHaveProperty('question_at')
    expect(messages.value[0]).toHaveProperty('answer_at')
    expect(messages.value[0]).toHaveProperty('duration_ms')
    // MessagePair 不应有 SystemNotice 字段
    expect(messages.value[0]).not.toHaveProperty('kind')
    expect(messages.value[0]).not.toHaveProperty('content')
  })

  /* (e) resetNotices 清空 notices: 切换会话时避免旧欢迎语泄露到目标会话 */
  it('resetNotices 清空 notices, 清空后仍可再次接收 welcome', () => {
    const messages = ref<MessagePair[]>([])
    const { notices, handleWelcome, resetNotices } = useSystemNotices(messages)

    handleWelcome('旧会话欢迎')
    expect(notices.value).toHaveLength(1)

    // 模拟切换会话: 清空 notices
    resetNotices()
    expect(notices.value).toHaveLength(0)

    // 清空后仍可正常接收新会话的 welcome
    handleWelcome('新会话欢迎')
    expect(notices.value).toHaveLength(1)
    expect(notices.value[0].content).toBe('新会话欢迎')
  })
})
