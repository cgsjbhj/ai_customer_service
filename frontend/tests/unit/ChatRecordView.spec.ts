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
import { defineComponent, h, nextTick } from 'vue'
import { NMessageProvider } from 'naive-ui'
import type { ChatMessageItem, ChatRecordExportData } from '@/api/modules/chat-record'

const chatRecordApi = vi.hoisted(() => ({
  mockListMessages: vi.fn(),
  mockListAvailableDates: vi.fn(),
  mockListGroups: vi.fn(),
  mockExportChatRecords: vi.fn(),
}))

vi.mock('@/api/modules/chat-record', () => ({
  listMessages: chatRecordApi.mockListMessages,
  listAvailableDates: chatRecordApi.mockListAvailableDates,
  listGroups: chatRecordApi.mockListGroups,
  exportChatRecords: chatRecordApi.mockExportChatRecords,
}))

// 组件依赖 useRoute（applySummaryDeepLink / watch 读取 route.query），无 router 注入时 setup 抛错
// query 经可变 holder 注入, 供深链/锚点用例按需设置
const routeState = vi.hoisted(() => ({ query: {} as Record<string, string> }))
vi.mock('vue-router', () => ({
  useRoute: () => ({ query: routeState.query }),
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
    vi.restoreAllMocks()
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

describe('ChatRecordView 超时事件深链锚点（spec: timeout-message-context）', () => {
  beforeEach(() => {
    routeState.query = {}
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
    vi.restoreAllMocks()
  })

  const ANCHOR_MS = new Date('2026-08-01T10:30:00+08:00').getTime()

  it('深链带 t 锚点 → 弹窗消息从锚点消息开始（之前的历史消息被切片）', async () => {
    routeState.query = {
      collect_date: '2026-08-01',
      roomid: 'room1',
      t: String(ANCHOR_MS),
    }
    chatRecordApi.mockListMessages.mockResolvedValue({
      messages: [
        imageMsg({ msgid: 'before-1', msgtime: '2026-08-01 10:00:00', content: '早前消息' }),
        imageMsg({ msgid: 'anchor', msgtime: '2026-08-01 10:30:00', content: '锚点消息' }),
        imageMsg({ msgid: 'after-1', msgtime: '2026-08-01 10:31:00', content: '后续消息' }),
      ],
      page: 1,
      page_size: 50,
    })

    const { wrapper, setup } = await mountView()

    expect(setup.showModal).toBe(true)
    const msgids = (setup.modalMessages as ChatMessageItem[]).map((m) => m.msgid)
    expect(msgids).toEqual(['anchor', 'after-1']) // 锚点之前的历史被切掉

    wrapper.unmount()
  })

  it('锚点前含解析失败时间的消息：不可定位的消息不阻断切片, 从首个可解析锚点起展示', async () => {
    const { wrapper, setup } = await mountView()
    chatRecordApi.mockListMessages.mockResolvedValue({
      messages: [
        imageMsg({ msgid: 'bad', msgtime: '无法解析', content: '坏时间' }),
        imageMsg({ msgid: 'ok', msgtime: '2026-08-01 10:30:00', content: '锚点' }),
      ],
      page: 1,
      page_size: 50,
    })
    setup.selectedDate = Date.now()
    await setup.openMessageModal('room1', '群', ANCHOR_MS)
    await flushPromises()

    expect((setup.modalMessages as ChatMessageItem[]).map((m) => m.msgid)).toEqual(['ok'])

    wrapper.unmount()
  })

  it('全部消息时间解析失败：定位降级为不切片（完整展示）', async () => {
    const { wrapper, setup } = await mountView()
    chatRecordApi.mockListMessages.mockResolvedValue({
      messages: [
        imageMsg({ msgid: 'bad-1', msgtime: '??', content: '坏时间1' }),
        imageMsg({ msgid: 'bad-2', msgtime: '??', content: '坏时间2' }),
      ],
      page: 1,
      page_size: 50,
    })
    setup.selectedDate = Date.now()
    await setup.openMessageModal('room1', '群', ANCHOR_MS)
    await flushPromises()

    expect((setup.modalMessages as ChatMessageItem[]).map((m) => m.msgid)).toEqual(['bad-1', 'bad-2'])

    wrapper.unmount()
  })
})

describe('ChatRecordView 导出', () => {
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
    vi.restoreAllMocks()
  })

  function findExportButton(view: ReturnType<typeof mountView>['view']) {
    const btn = view.findAll('button').find((b) => b.text().includes('导出'))
    expect(btn, '应存在「导出」按钮').toBeTruthy()
    return btn!
  }

  it('未选择采集日期时按钮禁用', async () => {
    const { wrapper, view, setup } = await mountView()
    setup.selectedDate = null
    await nextTick()

    const btn = findExportButton(view)
    expect(btn.attributes('disabled')).toBeDefined()
    wrapper.unmount()
  })

  it('点击导出成功触发浏览器下载', async () => {
    const createObjectURLSpy = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:mock')
    const revokeObjectURLSpy = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
    const anchorClickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(() => {})
    const appendSpy = vi.spyOn(document.body, 'appendChild')

    chatRecordApi.mockExportChatRecords.mockResolvedValue({
      filename: 'chat_records_2026-08-01.xlsx',
      content_base64: btoa('xlsx-bytes-content'),
    })

    const { wrapper, view, setup } = await mountView()
    setup.selectedDate = new Date('2026-08-01T00:00:00').getTime()
    await nextTick()
    const btn = findExportButton(view)
    await btn.trigger('click')
    await flushPromises()

    // 以选中日期 ISO 调用导出接口
    expect(chatRecordApi.mockExportChatRecords).toHaveBeenCalledTimes(1)
    expect(chatRecordApi.mockExportChatRecords).toHaveBeenCalledWith('2026-08-01')

    // base64 → Blob → objectURL → anchor 点击下载
    expect(createObjectURLSpy).toHaveBeenCalledTimes(1)
    expect(anchorClickSpy).toHaveBeenCalledTimes(1)
    expect(revokeObjectURLSpy).toHaveBeenCalledTimes(1)
    const anchor = appendSpy.mock.calls.find(([node]) => node instanceof HTMLAnchorElement)?.[0] as
      HTMLAnchorElement | undefined
    expect(anchor?.download).toBe('chat_records_2026-08-01.xlsx')

    wrapper.unmount()
  })

  it('导出进行中按钮 loading 且不可重复触发，结束后恢复', async () => {
    let resolveExport!: (v: ChatRecordExportData) => void
    chatRecordApi.mockExportChatRecords.mockImplementation(
      () => new Promise<ChatRecordExportData>((res) => (resolveExport = res)),
    )

    const { wrapper, view, setup } = await mountView()
    setup.selectedDate = new Date('2026-08-01T00:00:00').getTime()
    await nextTick()
    const btn = findExportButton(view)

    await btn.trigger('click')
    await nextTick()
    expect(setup.exporting).toBe(true)
    expect(btn.attributes('disabled')).toBeDefined()
    expect(btn.classes()).toContain('n-button--loading')
    expect(chatRecordApi.mockExportChatRecords).toHaveBeenCalledTimes(1)

    // loading 期间再点击不重复触发
    await btn.trigger('click')
    await nextTick()
    expect(chatRecordApi.mockExportChatRecords).toHaveBeenCalledTimes(1)

    resolveExport({ filename: 'chat_records_2026-08-01.xlsx', content_base64: btoa('xlsx-bytes') })
    await flushPromises()
    expect(setup.exporting).toBe(false)
    expect(btn.attributes('disabled')).toBeUndefined()
    expect(chatRecordApi.mockExportChatRecords).toHaveBeenCalledTimes(1)

    wrapper.unmount()
  })
})
