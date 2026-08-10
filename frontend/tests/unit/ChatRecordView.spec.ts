/**
 * ChatRecordView 图片消息渲染单测
 *
 * 验证「发送内容」列的图片渲染逻辑（spec: chat-record-view/spec.md）：
 * 1. image 消息 + image_url 非空 → 渲染 NImage 缩略图（src 正确、object-fit: cover、可预览）
 * 2. image 消息 + image_url 为空（null / 空串）→ 回退「【图片】」文字占位，不渲染 NImage、不抛错
 * 3. text 消息 → 照常显示 content，不渲染任何图片元素
 * 4. 同群多图 → 多个 NImage 由同一个 NImageGroup 接管（data-group-id 相同且非空，预览可连续翻阅）
 *
 * 策略：mount 组件（NMessageProvider 包裹以满足 useMessage 注入），mock chat-record API，
 * 通过 setupState 打开消息弹窗（openMessageModal），因 NModal 默认 teleport 到 body，
 * 故对 document.body 做 DOM 断言。
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { NMessageProvider } from 'naive-ui'
import type { ChatMessageItem } from '@/api/modules/chat-record'

const chatRecordApi = vi.hoisted(() => ({
  mockListMessages: vi.fn(),
  mockListAvailableDates: vi.fn(),
  mockListGroups: vi.fn(),
}))

vi.mock('@/api/modules/chat-record', () => ({
  listMessages: chatRecordApi.mockListMessages,
  listAvailableDates: chatRecordApi.mockListAvailableDates,
  listGroups: chatRecordApi.mockListGroups,
}))

import ChatRecordView from '@/views/chat-records/ChatRecordView.vue'

const Wrapper = defineComponent({
  components: { NMessageProvider, ChatRecordView },
  render() {
    return h(NMessageProvider, null, () => h(ChatRecordView))
  },
})

// <script setup> 组件的 setup 绑定通过 vm.$.setupState 访问（vm 自身不暴露）
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type SetupState = any

async function mountView() {
  const wrapper = mount(Wrapper)
  // onMounted 内 loadDates / loadGroups 的 resolve 消费掉
  await flushPromises()
  const view = wrapper.findComponent(ChatRecordView)
  const setup = view.vm.$.setupState as SetupState
  return { wrapper, view, setup }
}

async function openModal(setup: SetupState, messages: ChatMessageItem[]) {
  chatRecordApi.mockListMessages.mockResolvedValue({ messages, page: 1, page_size: 50 })
  // setupState 中顶层 ref 已解包，直接赋值即可（读写会同步到底层 ref）
  setup.selectedDate = Date.now()
  await setup.openMessageModal('room1', '测试群')
  await flushPromises()
}

function imageMsg(overrides: Partial<ChatMessageItem> = {}): ChatMessageItem {
  return {
    msgid: 'm1',
    from_user: 'u1',
    msgtype: 'image',
    content: null,
    msgtime: '2026-08-01 10:00:00',
    sender_type: 1,
    ...overrides,
  }
}

function bodyImgs(): HTMLImageElement[] {
  return Array.from(document.body.querySelectorAll<HTMLImageElement>('.n-image img'))
}

describe('ChatRecordView 图片消息渲染', () => {
  beforeEach(() => {
    chatRecordApi.mockListAvailableDates.mockResolvedValue([])
    chatRecordApi.mockListGroups.mockResolvedValue({
      items: [],
      page: 1,
      page_size: 20,
      total: 0,
    })
  })
  afterEach(() => {
    document.body.replaceChildren()
    vi.clearAllMocks()
  })

  it('image 消息有 image_url → 渲染 NImage 缩略图，src 正确且被 NImageGroup 接管', async () => {
    const { wrapper, setup } = await mountView()
    await openModal(setup, [
      imageMsg({ msgid: 'img-1', image_url: 'https://cos.example.com/a.jpg' }),
    ])

    const imgs = bodyImgs()
    expect(imgs.length).toBe(1)
    expect(imgs[0].getAttribute('src')).toBe('https://cos.example.com/a.jpg')
    // 处于 NImageGroup 内时 img 会带非空 data-group-id（group 外为空串）
    expect(imgs[0].getAttribute('data-group-id')).toBeTruthy()

    wrapper.unmount()
  })

  it('image 消息 image_url 为 null 或空串 → 回退「【图片】」文字占位，不渲染 NImage、不抛错', async () => {
    const { wrapper, setup } = await mountView()
    await openModal(setup, [
      imageMsg({ msgid: 'img-null', image_url: null }),
      imageMsg({ msgid: 'img-empty', image_url: '' }),
    ])

    expect(bodyImgs().length).toBe(0)
    const text = document.body.textContent ?? ''
    expect(text).toContain('【图片】')

    wrapper.unmount()
  })

  it('text 消息 → 显示 content，不渲染任何图片元素', async () => {
    const { wrapper, setup } = await mountView()
    await openModal(setup, [
      {
        msgid: 'txt-1',
        from_user: 'u1',
        msgtype: 'text',
        content: '你好，客服',
        msgtime: '2026-08-01 10:00:00',
        sender_type: 1,
      },
    ])

    expect(bodyImgs().length).toBe(0)
    const text = document.body.textContent ?? ''
    expect(text).toContain('你好，客服')

    wrapper.unmount()
  })

  it('同群多张带 image_url 的图片 → 全部渲染 NImage，且共享同一 NImageGroup（data-group-id 一致）', async () => {
    const { wrapper, setup } = await mountView()
    await openModal(setup, [
      imageMsg({ msgid: 'img-1', image_url: 'https://cos.example.com/1.jpg' }),
      imageMsg({ msgid: 'img-2', image_url: 'https://cos.example.com/2.jpg' }),
    ])

    const imgs = bodyImgs()
    expect(imgs.length).toBe(2)
    expect(imgs[0].getAttribute('src')).toBe('https://cos.example.com/1.jpg')
    expect(imgs[1].getAttribute('src')).toBe('https://cos.example.com/2.jpg')
    const groupIds = new Set(imgs.map((img) => img.getAttribute('data-group-id')))
    expect(groupIds.size).toBe(1)
    expect(groupIds.has('')).toBe(false)

    wrapper.unmount()
  })
})
