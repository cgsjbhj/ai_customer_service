/**
 * TimeoutRecordsView 查看消息入口单测（spec: timeout-message-context）
 *
 * 验证超时记录页「查看消息」操作列：
 * 1. 每行渲染「查看消息」按钮；
 * 2. 点击后跳转 chat-records 深链, query 携带 collect_date（北京时间换算）/ roomid / t（首条消息毫秒锚点）；
 * 3. 跨日边界换算正确（UTC 16:xx → 北京时间次日）。
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { NMessageProvider } from 'naive-ui'

const replyTimeoutApi = vi.hoisted(() => ({
  mockListTimeoutEvents: vi.fn(),
  mockAddFilterWord: vi.fn(),
  mockListFilterWords: vi.fn(),
  mockRemoveFilterWord: vi.fn(),
}))
const staffApi = vi.hoisted(() => ({ mockListStaff: vi.fn() }))
const routerPush = vi.hoisted(() => vi.fn())

vi.mock('@/api/modules/reply-timeout', () => ({
  listTimeoutEvents: replyTimeoutApi.mockListTimeoutEvents,
  addFilterWord: replyTimeoutApi.mockAddFilterWord,
  listFilterWords: replyTimeoutApi.mockListFilterWords,
  removeFilterWord: replyTimeoutApi.mockRemoveFilterWord,
}))
vi.mock('@/api/modules/staff', () => ({
  listStaff: staffApi.mockListStaff,
}))
vi.mock('vue-router', () => ({
  useRouter: () => ({ push: routerPush }),
}))

import TimeoutRecordsView from '@/views/timeout-records/TimeoutRecordsView.vue'

const Wrapper = defineComponent({
  components: { NMessageProvider, TimeoutRecordsView },
  render() {
    return h(NMessageProvider, null, () => h(TimeoutRecordsView))
  },
})

function eventItem(overrides: Partial<Record<string, unknown>> = {}) {
  return {
    id: 1,
    roomid: 'wr_1',
    room_name: '【新架构】金华市汇佳生态',
    first_msgid: 'm1',
    first_at: new Date('2026-11-13T11:00:00+08:00').getTime(),
    excerpt: '是',
    staff_wx_id: 'ZhouMin01',
    staff_name: null,
    rule_name: '默认',
    threshold_seconds: 600,
    reminded_at: '2026-11-13T11:10:00',
    status: 'pending_reply',
    replied_at: null,
    ...overrides,
  }
}

async function mountView() {
  replyTimeoutApi.mockListTimeoutEvents.mockResolvedValue({
    items: [eventItem()],
    page: 1,
    page_size: 20,
    total: 1,
  })
  replyTimeoutApi.mockListFilterWords.mockResolvedValue({ preset: ['好的'], custom: [] })
  staffApi.mockListStaff.mockResolvedValue({ items: [], page: 1, page_size: 1000, total: 0 })
  const wrapper = mount(Wrapper)
  await flushPromises()
  const view = wrapper.findComponent(TimeoutRecordsView)
  return { wrapper, view, setup: view.vm.$.setupState as Record<string, any> }
}

describe('TimeoutRecordsView 查看消息入口', () => {
  beforeEach(() => {
    routerPush.mockClear()
  })
  afterEach(() => {
    vi.clearAllMocks()
    vi.restoreAllMocks()
  })

  it('每行渲染「查看消息」按钮, 点击跳转深链携带 roomid/collect_date/t', async () => {
    const { wrapper } = await mountView()
    const btn = wrapper.findAll('button').find((b) => b.text().includes('查看消息'))
    expect(btn, '应存在「查看消息」按钮').toBeTruthy()

    await btn!.trigger('click')

    expect(routerPush).toHaveBeenCalledTimes(1)
    const arg = routerPush.mock.calls[0][0]
    expect(arg.name).toBe('chat-records')
    expect(arg.query.roomid).toBe('wr_1')
    expect(arg.query.collect_date).toBe('2026-11-13')
    expect(arg.query.t).toBe(String(new Date('2026-11-13T11:00:00+08:00').getTime()))

    wrapper.unmount()
  })

  it('跨日边界：北京时间 00:10（UTC 前一日 16:10）→ collect_date 取北京时间日期', async () => {
    // 2026-11-14 00:10 北京时间 = 2026-11-13T16:10:00Z
    replyTimeoutApi.mockListTimeoutEvents.mockResolvedValue({
      items: [eventItem({ first_at: new Date('2026-11-13T16:10:00Z').getTime() })],
      page: 1,
      page_size: 20,
      total: 1,
    })
    staffApi.mockListStaff.mockResolvedValue({ items: [], page: 1, page_size: 1000, total: 0 })
    const wrapper = mount(Wrapper)
    await flushPromises()

    const btn = wrapper.findAll('button').find((b) => b.text().includes('查看消息'))
    await btn!.trigger('click')

    const arg = routerPush.mock.calls[0][0]
    expect(arg.query.collect_date).toBe('2026-11-14') // 固定 +8 换算, 不随浏览器时区漂移

    wrapper.unmount()
  })

  it('提醒时间/回复时间按北京时间展示（UTC ISO 固定 +8, 不显示 UTC 原值）', async () => {
    // 生产事件 1443：接口返回 UTC 08:23:24/08:19:47, 北京时间应为 16:23:24/16:19:47（下午）
    const { wrapper, setup } = await mountView()
    const remindCol = setup.columns.find((c: Record<string, unknown>) => c.key === 'reminded_at')
    const replyCol = setup.columns.find((c: Record<string, unknown>) => c.key === 'replied_at')

    const reminded = remindCol.render({ reminded_at: '2026-11-16T08:23:24.669000+00:00' })
    expect(reminded).toBe('2026-11-16 16:23:24')

    const replied = replyCol.render({ replied_at: '2026-11-16T08:19:47.836000+00:00' })
    expect(replied).toBe('2026-11-16 16:19:47')
    expect(replyCol.render({ replied_at: null })).toBe('-')

    wrapper.unmount()
  })

  it('提问时间列展示首条客户消息（first_at 毫秒）的北京时间, 空值兜底「-」', async () => {
    // 生产事件 1902：first_at=1794884872244（2026-11-17 11:07:52 北京）——与提醒时间分列, 消除"会话开始"误读
    const { wrapper, setup } = await mountView()
    const col = setup.columns.find((c: Record<string, unknown>) => c.key === 'first_at')
    expect(col, '应存在「提问时间」列').toBeTruthy()

    expect(col.render({ first_at: 1794884872244 })).toBe('2026-11-17 11:07:52')
    expect(col.render({ first_at: 0 })).toBe('-')
    expect(col.render({})).toBe('-')

    wrapper.unmount()
  })
})

describe('TimeoutRecordsView 过滤词池（spec: timeout-filter-pool）', () => {
  beforeEach(() => {
    routerPush.mockClear()
  })
  afterEach(() => {
    vi.clearAllMocks()
    vi.restoreAllMocks()
  })

  function placeholderEvent() {
    return eventItem({ id: 2, excerpt: '【图片】' })
  }

  it('勾选即调 addFilterWord（无确认弹窗）, 成功后词条置已入池', async () => {
    replyTimeoutApi.mockAddFilterWord.mockResolvedValue({ word: '是', added: true })
    const { wrapper, setup } = await mountView()

    await setup.togglePool(eventItem(), true) // 勾选 = 直接入池函数, 中间无确认环节
    await flushPromises()

    expect(replyTimeoutApi.mockAddFilterWord).toHaveBeenCalledWith('是')
    expect(setup.pooledWords.has('是')).toBe(true)

    wrapper.unmount()
  })

  it('词条已存在（added=false）幂等, 复选框仍置选中且只调一次', async () => {
    replyTimeoutApi.mockAddFilterWord.mockResolvedValue({ word: '是', added: false })
    const { wrapper, setup } = await mountView()

    await setup.togglePool(eventItem(), true)
    await flushPromises()

    expect(replyTimeoutApi.mockAddFilterWord).toHaveBeenCalledTimes(1)
    expect(setup.pooledWords.has('是')).toBe(true)

    wrapper.unmount()
  })

  it('取消勾选调 removeFilterWord 并移出过滤池（removed=true 时勾选态同步清除）', async () => {
    replyTimeoutApi.mockRemoveFilterWord.mockResolvedValue({ word: '是', removed: true })
    const { wrapper, setup } = await mountView()
    setup.pooledWords.add('是')

    await setup.togglePool(eventItem(), false)
    await flushPromises()

    expect(replyTimeoutApi.mockRemoveFilterWord).toHaveBeenCalledWith('是')
    expect(setup.pooledWords.has('是')).toBe(false)

    wrapper.unmount()
  })

  it('取消勾选词条不在池（removed=false）仅提示, 不误删其它勾选态', async () => {
    replyTimeoutApi.mockRemoveFilterWord.mockResolvedValue({ word: '是', removed: false })
    const { wrapper, setup } = await mountView()
    setup.pooledWords.add('是')
    setup.pooledWords.add('好的')

    await setup.togglePool(eventItem(), false)
    await flushPromises()

    expect(setup.pooledWords.has('是')).toBe(true) // 未移除
    expect(setup.pooledWords.has('好的')).toBe(true)

    wrapper.unmount()
  })

  it('非文本占位摘要（【图片】）行复选框禁用', async () => {
    const { wrapper, setup } = await mountView()

    const cell = setup.columns[0].render(placeholderEvent()) as { props: { disabled: boolean } }
    expect(cell.props.disabled).toBe(true)
    const textCell = setup.columns[0].render(eventItem()) as { props: { disabled: boolean } }
    expect(textCell.props.disabled).toBe(false)

    wrapper.unmount()
  })

  it('过滤词库抽屉：预置只读展示, 自定义词条带删除且调用 removeFilterWord', async () => {
    const { wrapper, setup } = await mountView()
    replyTimeoutApi.mockListFilterWords.mockResolvedValue({
      preset: ['好的', '收到'],
      custom: [
        { word: '是', mode: 'exact', source: 'timeout_record' },
        { word: '嗯呢', mode: 'contains' },
      ],
    })

    await setup.openLibrary()
    await flushPromises()
    expect(replyTimeoutApi.mockListFilterWords).toHaveBeenCalled()

    const text = document.body.textContent ?? ''
    expect(text).toContain('好的')
    expect(text).toContain('是')
    expect(text).toContain('勾选沉淀')

    replyTimeoutApi.mockRemoveFilterWord.mockResolvedValue({ word: '是', removed: true })
    await setup.onRemoveCustom({ word: '是', mode: 'exact', source: 'timeout_record' })
    await flushPromises()
    expect(replyTimeoutApi.mockRemoveFilterWord).toHaveBeenCalledWith('是')

    wrapper.unmount()
  })
})
