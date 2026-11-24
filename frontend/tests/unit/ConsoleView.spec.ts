/**
 * 控制中心页面单测（spec: system-config「控制中心页面」）
 *
 * 验证：
 * 1. 挂载加载配置回显（开关/阈值）
 * 2. 保存携带开关+阈值并回显新值（即时反馈）
 * 3. 快捷入口跳转群绑定管理/员工管理（窄边界聚合）
 * 4. 日报超时统计独立配置：加载回显 + 阈值保存分钟换算 + 与提醒配置互不触碰（spec: chat-reply-timeout-metric）
 *
 * 策略：mock system-config API 与 message；setupState 断言 + DOM 文本断言。
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'

const configApi = vi.hoisted(() => ({
  mockGet: vi.fn(),
  mockSave: vi.fn(),
  mockGetPush: vi.fn(),
  mockSavePush: vi.fn(),
  mockGetRpt: vi.fn(),
  mockSaveRpt: vi.fn(),
  mockSaveRptRules: vi.fn(),
}))

vi.mock('@/api/modules/system-config', async (importOriginal) => ({
  // normalizeReportTimeoutRule 为纯函数直接用真实实现, 仅 mock 接口请求
  ...(await importOriginal<typeof import('@/api/modules/system-config')>()),
  getReplyTimeoutConfig: configApi.mockGet,
  saveReplyTimeoutConfig: configApi.mockSave,
  getReportPushConfig: configApi.mockGetPush,
  saveReportPushConfig: configApi.mockSavePush,
  getReportTimeoutConfig: configApi.mockGetRpt,
  saveReportTimeoutThreshold: configApi.mockSaveRpt,
  saveReportTimeoutRules: configApi.mockSaveRptRules,
}))

const staffApi = vi.hoisted(() => ({
  mockList: vi.fn(),
}))

vi.mock('@/api/modules/staff', () => ({
  listStaff: staffApi.mockList,
}))

const syncApi = vi.hoisted(() => ({
  mockStatus: vi.fn(),
  mockMode: vi.fn(),
}))

vi.mock('@/api/modules/binding-sync', () => ({
  getBindingSyncStatus: syncApi.mockStatus,
  saveBindingMode: syncApi.mockMode,
}))

const trApi = vi.hoisted(() => ({ mockGet: vi.fn(), mockSave: vi.fn() }))
const agApi = vi.hoisted(() => ({ mockGet: vi.fn(), mockSave: vi.fn() }))

vi.mock('@/api/modules/reply-timeout', async (importOriginal) => ({
  // normalizeTimeoutRule 为纯函数直接用真实实现, 仅 mock 接口请求
  ...(await importOriginal<typeof import('@/api/modules/reply-timeout')>()),
  getTimeoutRules: trApi.mockGet,
  saveTimeoutRules: trApi.mockSave,
  getAdminGroupConfig: agApi.mockGet,
  saveAdminGroupConfig: agApi.mockSave,
}))

vi.mock('@/plugins/naive-ui', () => ({
  message: { success: vi.fn(), error: vi.fn() },
}))

import ConsoleView from '@/views/console/ConsoleView.vue'

const push = vi.fn()
vi.mock('vue-router', () => ({
  useRouter: () => ({ push }),
}))

function mountView() {
  return mount(ConsoleView, {
    global: {
      stubs: {
        // 离散 NText 内嵌渲染成本高, 直接透传内容
        'n-text': { template: '<span><slot /></span>' },
      },
    },
  })
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type SetupState = any

describe('ConsoleView', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    push.mockReset()
    configApi.mockGet.mockResolvedValue({ enabled: false, threshold_seconds: 900 })
    configApi.mockGetPush.mockResolvedValue({ enabled: false, receivers: [] })
    configApi.mockGetRpt.mockResolvedValue({ threshold_seconds: 900, rules: [] })
    syncApi.mockStatus.mockResolvedValue({ mode: 'review', pending_count: 0, is_default_rules: true })
    trApi.mockGet.mockResolvedValue({ rules: [], whitelist: [] })
    agApi.mockGet.mockResolvedValue({ enabled: false, webhook_url: '' })
    staffApi.mockList.mockResolvedValue({
      items: [
        { id: 1, wx_user_id: 'a', name: '甲', is_active: true },
        { id: 2, wx_user_id: 'b', name: '乙', is_active: true },
      ],
      total: 2,
    })
  })

  it('挂载加载配置并回显（阈值分钟换算）', async () => {
    configApi.mockGet.mockResolvedValueOnce({ enabled: true, threshold_seconds: 600 })
    const wrapper = mountView()
    await flushPromises()

    expect(configApi.mockGet).toHaveBeenCalled()
    const setup: SetupState = wrapper.vm.$.setupState
    expect(setup.enabled).toBe(true)
    expect(setup.thresholdMinutes).toBe(10) // 600 秒 → 10 分钟
  })

  it('日报超时统计：加载回显 + 保存阈值分钟换算（与提醒配置互不触碰）', async () => {
    configApi.mockGetRpt.mockResolvedValueOnce({ threshold_seconds: 1800, rules: [] })
    const wrapper = mountView()
    await flushPromises()

    const setup: SetupState = wrapper.vm.$.setupState
    expect(setup.rptThresholdMinutes).toBe(30) // 1800 秒 → 30 分钟

    configApi.mockSaveRpt.mockResolvedValueOnce({ threshold_seconds: 600, rules: [] })
    setup.rptThresholdMinutes = 10
    await setup.onSaveRpt()
    await flushPromises()

    expect(configApi.mockSaveRpt).toHaveBeenCalledWith(600) // 10 分钟 ×60
    expect(setup.rptThresholdMinutes).toBe(10)
    // 日报超时保存不触碰提醒配置（两套配置独立）
    expect(configApi.mockSave).not.toHaveBeenCalled()
  })

  it('日报超时分档规则：限时星期缺失被拦截；合法规则正常提交', async () => {
    const wrapper = mountView()
    await flushPromises()
    const setup: SetupState = wrapper.vm.$.setupState

    setup.rptRules = [
      {
        name: '坏档',
        staff_wx_ids: ['a'],
        threshold_seconds: 1800,
        schedule: { weekdays: [], start: '09:00', end: '18:00' },
      },
    ]
    await setup.onSaveRptRules()
    await flushPromises()
    expect(configApi.mockSaveRptRules).not.toHaveBeenCalled() // 前置校验拦截

    configApi.mockSaveRptRules.mockResolvedValueOnce({ rules: [] })
    setup.rptRules = [{ name: '30分钟档', staff_wx_ids: ['a'], threshold_seconds: 1800 }]
    await setup.onSaveRptRules()
    await flushPromises()
    expect(configApi.mockSaveRptRules).toHaveBeenCalledWith([
      { name: '30分钟档', staff_wx_ids: ['a'], threshold_seconds: 1800 },
    ])
  })

  it('报告推送：加载回显 + 保存携带接收人', async () => {
    configApi.mockGetPush.mockResolvedValueOnce({ enabled: false, receivers: ['a'] })
    configApi.mockSavePush.mockResolvedValueOnce({ enabled: true, receivers: ['a', 'b'] })
    const wrapper = mountView()
    await flushPromises()

    const setup: SetupState = wrapper.vm.$.setupState
    expect(setup.pushReceivers).toEqual(['a'])
    setup.pushEnabled = true
    setup.pushReceivers = ['a', 'b']
    await setup.onSavePush()
    await flushPromises()

    expect(configApi.mockSavePush).toHaveBeenCalledWith({ enabled: true, receivers: ['a', 'b'] })
    expect(setup.pushReceivers).toEqual(['a', 'b'])
    // 员工选项来自在职员工列表
    expect(setup.staffOptions).toHaveLength(2)
  })

  it('保存携带开关与阈值并回显新值（分钟录入秒存储）', async () => {
    configApi.mockGet.mockResolvedValue({ enabled: false, threshold_seconds: 900 })
    configApi.mockSave.mockResolvedValueOnce({ enabled: true, threshold_seconds: 300 })
    const wrapper = mountView()
    await flushPromises()

    const setup: SetupState = wrapper.vm.$.setupState
    setup.enabled = true
    setup.thresholdMinutes = 5
    await setup.onSave()
    await flushPromises()

    expect(configApi.mockSave).toHaveBeenCalledWith({ enabled: true, threshold_seconds: 300 }) // 5 分钟 ×60
    expect(setup.enabled).toBe(true)
    expect(setup.thresholdMinutes).toBe(5)
  })

  it('快捷入口提供群绑定管理与员工管理跳转', async () => {
    configApi.mockGet.mockResolvedValue({ enabled: false, threshold_seconds: 900 })
    const wrapper = mountView()
    await flushPromises()

    const setup: SetupState = wrapper.vm.$.setupState
    setup.onSave // noop 引用防 tree-shake 误报
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const buttons = wrapper.findAll('button')
    const labels = buttons.map((b) => b.text())
    expect(labels).toContain('群绑定管理')
    expect(labels).toContain('员工管理')
    await buttons.find((b) => b.text() === '群绑定管理')?.trigger('click')
    expect(push).toHaveBeenCalledWith({ name: 'rooms' })
  })
})


describe('ConsoleView 值班规则编辑器（spec: reply-timeout-duty-rule）', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    configApi.mockGet.mockResolvedValue({ enabled: false, threshold_seconds: 900 })
    configApi.mockGetPush.mockResolvedValue({ enabled: false, receivers: [] })
    configApi.mockGetRpt.mockResolvedValue({ threshold_seconds: 900, rules: [] })
    staffApi.mockList.mockResolvedValue({ items: [], page: 1, page_size: 1000, total: 0 })
    syncApi.mockStatus.mockResolvedValue({ mode: 'review', pending_count: 0, is_default_rules: true })
    trApi.mockGet.mockResolvedValue({ rules: [], whitelist: [] })
    agApi.mockGet.mockResolvedValue({ enabled: false, webhook_url: '' })
  })

  async function setup() {
    const wrapper = mountView()
    await flushPromises()
    const view = wrapper.findComponent(ConsoleView)
    return { wrapper, s: view.vm.$.setupState as SetupState }
  }

  it('类型切换值班：负责人清空、值班对象初始化；切回普通：值班对象清空', async () => {
    const { wrapper, s } = await setup()
    const rule = { name: '值班规则', type: 'normal' as const, staff_wx_ids: ['a', 'b'], threshold_seconds: 1200 }

    s.onRuleTypeChange(rule, 'duty')
    expect(rule.type).toBe('duty')
    expect(rule.staff_wx_ids).toEqual([])
    expect(rule.notify_wx_ids).toEqual([])

    s.onRuleTypeChange(rule, 'normal')
    expect(rule.notify_wx_ids).toBeUndefined()

    wrapper.unmount()
  })

  it('限时开关默认工作日 18:30-09:00（跨零点标识）；快捷键周末/每天生效', async () => {
    const { wrapper, s } = await setup()
    const rule: Record<string, unknown> = { name: 'R', type: 'normal', staff_wx_ids: [], threshold_seconds: 300 }

    s.toggleSchedule(rule as never)
    expect(rule.schedule).toEqual({ weekdays: [1, 2, 3, 4, 5], start: '18:30', end: '09:00' })
    expect(s.isCrossMidnight(rule as never)).toBe(true)

    s.applyWeekdayPreset(rule as never, 'weekend')
    expect((rule.schedule as { weekdays: number[] }).weekdays).toEqual([6, 7])
    s.applyWeekdayPreset(rule as never, 'all')
    expect((rule.schedule as { weekdays: number[] }).weekdays).toEqual([1, 2, 3, 4, 5, 6, 7])

    s.toggleSchedule(rule as never)
    expect(rule.schedule).toBeUndefined()

    wrapper.unmount()
  })

  it('值班对象未填保存被拦截（不发请求）；填齐后正常提交', async () => {
    const { wrapper, s } = await setup()
    trApi.mockSave.mockResolvedValue({ rules: [], whitelist: [] })
    s.trRules = [
      { name: '夜间值班', type: 'duty', staff_wx_ids: [], threshold_seconds: 1200, notify_wx_ids: [] },
      { name: '普通', staff_wx_ids: ['a'], threshold_seconds: 300 },
    ]
    s.trWhitelist = []

    await s.onSaveTr()
    await flushPromises()
    expect(trApi.mockSave).not.toHaveBeenCalled()

    s.trRules[0].notify_wx_ids = ['GuanMaiKeFu3']
    await s.onSaveTr()
    await flushPromises()
    expect(trApi.mockSave).toHaveBeenCalledTimes(1)
    const payload = trApi.mockSave.mock.calls[0][0]
    expect(payload.rules[0].type).toBe('duty')
    expect(payload.rules[0].notify_wx_ids).toEqual(['GuanMaiKeFu3'])

    wrapper.unmount()
  })

  it('保存前重拉词库合并勾选沉淀词条（source=timeout_record 不被旧快照覆盖丢失）', async () => {
    const { wrapper, s } = await setup()
    trApi.mockSave.mockResolvedValue({ rules: [], whitelist: [] })
    s.trRules = []
    // 抽屉打开时的旧快照：仅一条页面编辑词条
    s.trWhitelist = [{ word: '页面词', mode: 'exact' }]
    // 保存瞬间服务器最新词库：页面打开期间由超时记录页勾选沉淀了一条
    trApi.mockGet.mockResolvedValue({
      rules: [],
      whitelist: [
        { word: '页面词', mode: 'exact' },
        { word: '沉淀词', mode: 'exact', source: 'timeout_record' },
      ],
    })

    await s.onSaveTr()
    await flushPromises()
    expect(trApi.mockSave).toHaveBeenCalledTimes(1)
    const payload = trApi.mockSave.mock.calls[0][0]
    const words = payload.whitelist.map((w: { word: string }) => w.word)
    expect(words).toContain('沉淀词') // 沉淀词条被合并提交, 不丢失
    expect(words.filter((w: string) => w === '页面词')).toHaveLength(1) // 页面编辑词不重复

    wrapper.unmount()
  })
})
