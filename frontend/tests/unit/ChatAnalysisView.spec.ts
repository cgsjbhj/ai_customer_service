import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const staffTimeliness = vi.fn()

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: vi.fn() }),
}))

vi.mock('@/plugins/naive-ui', () => ({
  message: { warning: vi.fn(), info: vi.fn(), success: vi.fn() },
}))

vi.mock('@/api/modules/chat-analysis-report', () => ({
  SLOT_OPTIONS: [{ label: '白天', value: 'day' }],
  listReportDateSlots: vi.fn().mockResolvedValue([{ report_date: '2026-08-01', time_slot: 'day' }]),
  getOverview: vi.fn().mockResolvedValue({ buckets: {} }),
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
  getReportMarkdown: vi.fn(),
}))

import ChatAnalysisView from '@/views/chat-analysis/ChatAnalysisView.vue'

const CardStub = {
  props: ['title'],
  template: '<section :data-card-title="title"><slot /></section>',
}
const DataTableStub = { template: '<div><slot /></div>' }
const EmptyStub = { props: ['description'], template: '<div>{{ description }}</div>' }
const SlotStub = { template: '<div><slot /></div>' }

function mountView() {
  return mount(ChatAnalysisView, {
    global: {
      stubs: {
        NButton: SlotStub,
        NCard: CardStub,
        NDataTable: DataTableStub,
        NEmpty: EmptyStub,
        NGrid: SlotStub,
        NGridItem: SlotStub,
        NProgress: SlotStub,
        NSelect: SlotStub,
        NSpace: SlotStub,
        NStatistic: SlotStub,
        NTag: SlotStub,
      },
    },
  })
}

const coverage = {
  total_event_count: 5,
  assigned_staff_event_count: 2,
  unmatched_staff_event_count: 1,
  bot_event_count: 1,
  unanswered_event_count: 1,
}

describe('ChatAnalysisView employee timeliness', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders employee timeliness immediately after KPI with coverage and special groups', async () => {
    staffTimeliness.mockResolvedValue({
      coverage,
      departments: [{ department_id: 1, department_name: '客服部', staffs: [] }],
      unassigned_department_staffs: [{ staff_id: 2, staff_name: '李四', buckets: {} }],
      unmatched_responders: [{ staff_id: null, staff_name: null, responder_wx_user_id: 'former-staff', buckets: {} }],
    })

    const wrapper = mountView()
    await flushPromises()

    const titles = wrapper.findAll('[data-card-title]').map((card) => card.attributes('data-card-title'))
    expect(titles.slice(0, 2)).toEqual(['一、KPI 一览图', '二、员工时效分布（按部门）'])
    expect(wrapper.text()).toContain('事件总数')
    expect(wrapper.text()).toContain('未匹配人工回复')
    expect(wrapper.text()).toContain('未分配部门员工')
    expect(wrapper.text()).toContain('未匹配回复人（待维护员工主数据）')
    wrapper.unmount()
  })

  it('explains why no assigned staff data is available', async () => {
    staffTimeliness.mockResolvedValue({
      coverage: { ...coverage, assigned_staff_event_count: 0 },
      departments: [],
      unassigned_department_staffs: [],
      unmatched_responders: [],
    })

    const wrapper = mountView()
    await flushPromises()

    expect(wrapper.text()).toContain('当前时段没有已归属员工回复')
    expect(wrapper.text()).toContain('机器人、未回复及未匹配人工回复数量核对')
    wrapper.unmount()
  })
})
