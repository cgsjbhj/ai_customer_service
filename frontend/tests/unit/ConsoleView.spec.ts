/**
 * 控制中心页面单测（spec: system-config「控制中心页面」）
 *
 * 验证：
 * 1. 挂载加载配置回显（开关/阈值）
 * 2. 保存携带开关+阈值并回显新值（即时反馈）
 * 3. 快捷入口跳转群绑定管理/员工管理（窄边界聚合）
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
}))

vi.mock('@/api/modules/system-config', () => ({
  getReplyTimeoutConfig: configApi.mockGet,
  saveReplyTimeoutConfig: configApi.mockSave,
  getReportPushConfig: configApi.mockGetPush,
  saveReportPushConfig: configApi.mockSavePush,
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

vi.mock('@/api/modules/reply-timeout', () => ({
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

