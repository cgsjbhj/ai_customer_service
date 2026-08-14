import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const staffTimeliness = vi.fn()
let updateExpandedNames: ((names: Array<string | number>) => void) | null = null

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: vi.fn() }),
}))

vi.mock('@/plugins/naive-ui', () => ({
  message: { warning: vi.fn(), info: vi.fn(), success: vi.fn(), error: vi.fn() },
  loadingBar: { start: vi.fn(), finish: vi.fn(), error: vi.fn() },
}))

vi.mock('@/api/modules/chat-analysis-report', () => ({
  SLOT_OPTIONS: [{ label: '白天', value: 'day' }],
  listReportDateSlots: vi.fn().mockResolvedValue([{ report_date: '2026-08-01', time_slot: 'day' }]),
  getModuleStatus: vi.fn().mockResolvedValue({
    overview: true, behavior: true, staff_timeliness: true, customer_volume: true, demand: true,
    sentiment: true, service_quality: true, product_issues: true, risk: true, segmentation: true, timeout: true,
  }),
  getOverview: vi.fn().mockResolvedValue({
    total_turns: 9, avg_reply_seconds: 120, answered_count: 7, timeout_count: 2, timeout_rate: 0.25,
    unanswered_count: 1, customer_count: 5, staff_count: 2,
  }),
  getBehavior: vi.fn().mockResolvedValue(null),
  getStaffTimeliness: (...args: unknown[]) => staffTimeliness(...args),
  getCustomerVolume: vi.fn().mockResolvedValue({ items: [] }),
  getDemand: vi.fn().mockResolvedValue(null),
  getSentiment: vi.fn().mockResolvedValue(null),
  getServiceQuality: vi.fn().mockResolvedValue(null),
  getProductIssues: vi.fn().mockResolvedValue(null),
  getRisk: vi.fn().mockResolvedValue(null),
  getSegmentation: vi.fn().mockResolvedValue(null),
  getTimeoutConversations: vi.fn().mockResolvedValue({ items: [], total: 0 }),
  exportTimeoutConversations: vi.fn().mockResolvedValue({ filename: 'x.xlsx', content_base64: '' }),
  getReportMarkdown: vi.fn(),
}))

import ChatAnalysisView from '@/views/chat-analysis/ChatAnalysisView.vue'
import * as api from '@/api/modules/chat-analysis-report'

const SlotStub = { template: '<div><slot /></div>' }
// 注意：naive-ui 组件的 name 不含 N 前缀（NCollapse→Collapse），stubs 必须用真实 name 才能命中
const CollapseItemStub = { props: ['title'], template: '<div class="collapse-item">{{ title }}<slot /></div>' }
const CollapseStub = {
  name: 'Collapse',
  setup(_: Record<string, unknown>, ctx: { slots: { default?: () => unknown }; attrs: Record<string, unknown> }) {
    // @update:expanded-names 编译后的 attrs 键带冒号
    updateExpandedNames = ctx.attrs['onUpdate:expandedNames'] as ((n: Array<string | number>) => void) | null
    return () => ctx.slots.default?.()
  },
}

function mountView() {
  updateExpandedNames = null
  return mount(ChatAnalysisView, {
    global: {
      stubs: {
        Button: SlotStub,
        Card: { props: ['title'], template: '<section>{{ title }}<slot /></section>' },
        Collapse: CollapseStub,
        CollapseItem: CollapseItemStub,
        DataTable: SlotStub,
        Empty: { props: ['description'], template: '<div>{{ description }}</div>' },
        Grid: SlotStub,
        GridItem: SlotStub,
        Progress: SlotStub,
        Select: SlotStub,
        Space: SlotStub,
        Spin: SlotStub,
        Statistic: { props: ['label', 'value'], template: '<div>{{ label }}:{{ value }}</div>' },
        Tag: SlotStub,
        Tooltip: SlotStub,
      },
    },
  })
}

describe('ChatAnalysisView lazy load + dual track', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('mounts loading only module-status + overview (lazy)', async () => {
    staffTimeliness.mockResolvedValue({
      exclusive: { coverage: {}, departments: [], unassigned_department_staffs: [] },
      shared: { coverage: {}, team: {}, individual_contrib: [] },
      unmatched_responders: [],
    })
    const wrapper = mountView()
    await flushPromises()

    expect(api.getModuleStatus).toHaveBeenCalledTimes(1)
    expect(api.getOverview).toHaveBeenCalledTimes(1)
    expect(staffTimeliness).not.toHaveBeenCalled()
    expect(api.getBehavior).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('总回合数')
    wrapper.unmount()
  })

  it('formats float reply seconds without float tail (444.3s -> 7分24秒)', async () => {
    vi.mocked(api.getOverview).mockResolvedValueOnce({
      total_turns: 9, avg_reply_seconds: 444.3, answered_count: 7, timeout_count: 2, timeout_rate: 0.25,
      unanswered_count: 1, customer_count: 5, staff_count: 2,
    })
    const wrapper = mountView()
    await flushPromises()

    expect(wrapper.text()).toContain('平均回复:7分24秒')
    expect(wrapper.text()).not.toContain('24.3000')
    wrapper.unmount()
  })

  it('expanding staff triggers staff timeliness load and renders dual track', async () => {
    staffTimeliness.mockResolvedValue({
      exclusive: {
        coverage: { total_event_count: 3, answered_count: 2, miss_count: 1, bot_event_count: 0, unmatched_staff_event_count: 0 },
        departments: [{
          department_id: 1, department_name: '客服部',
          staffs: [{ staff_id: 1, staff_name: '张三', replied_room_count: 2, message_count: 20, avg_reply_seconds: 120, median_reply_seconds: 120, p90_reply_seconds: 150, timeout_count: 0, timeout_rate: 0, miss_count: 1 }],
        }],
        unassigned_department_staffs: [],
      },
      shared: {
        coverage: { total_event_count: 2, individual_contrib_count: 1, team_miss_count: 1, bot_event_count: 0, unmatched_staff_event_count: 0 },
        team: { first_response_p50_seconds: 60, first_response_p90_seconds: 60, team_miss_count: 1, team_miss_rate: 0.5 },
        individual_contrib: [{ staff_id: 2, staff_name: '李四', replied_room_count: 1, first_response_count: 1, message_count: 5, avg_reply_seconds: 60, median_reply_seconds: 60, p90_reply_seconds: 60, timeout_count: 0, timeout_rate: 0 }],
      },
      unmatched_responders: [{ responder_wx_user_id: 'former', replied_room_count: 1, reply_count: 1, message_count: 0 }],
    })
    const wrapper = mountView()
    await flushPromises()

    expect(updateExpandedNames).not.toBeNull()
    updateExpandedNames!(['overview', 'staff'])
    await flushPromises()

    expect(staffTimeliness).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('独占组')
    expect(wrapper.text()).toContain('共享组')
    wrapper.unmount()
  })
})
