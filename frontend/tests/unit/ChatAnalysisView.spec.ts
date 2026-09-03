import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h, type VNodeChild } from 'vue'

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
  getMonthlyReportDates: vi.fn().mockResolvedValue([]),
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
  getMonthlyTimeoutConversations: vi.fn().mockResolvedValue({ items: [], total: 0 }),
  exportMonthlyTimeoutConversations: vi.fn().mockResolvedValue({ filename: 'x.xlsx', content_base64: '' }),
  getGroupReplyStats: vi.fn().mockResolvedValue({ items: [] }),
  pushReportShare: vi.fn().mockResolvedValue({ share_url: 'https://cos.example.com/report.html', reused: false }),
}))

import ChatAnalysisView from '@/views/chat-analysis/ChatAnalysisView.vue'
import * as api from '@/api/modules/chat-analysis-report'

const SlotStub = { template: '<div><slot /></div>' }
// DataTable stub：渲染每列 title（title 可为函数，由 renderMetricHeader 生成）+ 每行 render 输出
const DataTableStub = defineComponent({
  props: { columns: { type: Array, required: true }, data: { type: Array, required: true } },
  setup(props: { columns: Array<{ title?: (() => VNodeChild) | string }>; data: Array<Record<string, unknown>> }) {
    return () =>
      h('table', [
        h('thead', [
          h(
            'tr',
            props.columns.map((c, i) => h('th', { key: i }, [typeof c.title === 'function' ? c.title() : String(c.title ?? '')])),
          ),
        ]),
        h(
          'tbody',
          props.data.map((row, ri) =>
            h(
              'tr',
              { key: ri },
              props.columns.map((c, ci) => {
                const col = c as { key?: string; render?: (row: Record<string, unknown>) => VNodeChild }
                return h('td', { key: ci }, [col.render ? col.render(row) : String(row[col.key ?? ''] ?? '')])
              }),
            ),
          ),
        ),
      ])
  },
})
// 注意：naive-ui 组件的 name 不含 N 前缀（NCollapse→Collapse），stubs 必须用真实 name 才能命中
const CollapseItemStub = { props: ['title'], template: '<div class="collapse-item">{{ title }}<slot /></div>' }
// RadioGroup/RadioButton 桩：捕获组级 update:value 处理器，按钮点击触发（模拟 v-model 切 Tab）
let updateRadioValue: ((value: string | number) => void) | null = null
const RadioGroupStub = {
  name: 'RadioGroup',
  setup(_: Record<string, unknown>, ctx: { slots: { default?: () => unknown }; attrs: Record<string, unknown> }) {
    updateRadioValue = ctx.attrs['onUpdate:value'] as ((v: string | number) => void) | null
    return () => ctx.slots.default?.()
  },
}
const RadioButtonStub = {
  name: 'RadioButton',
  props: { label: { type: [String, Number], default: '' }, value: { type: [String, Number], default: '' } },
  setup(props: { label: string | number; value: string | number }, ctx: { slots: { default?: () => unknown } }) {
    return () => h('button', { class: 'radio-btn', onClick: () => updateRadioValue?.(props.value) }, ctx.slots.default?.())
  },
}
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
  updateRadioValue = null
  return mount(ChatAnalysisView, {
    global: {
      stubs: {
        Button: SlotStub,
        Card: { props: ['title'], template: '<section>{{ title }}<slot /></section>' },
        Collapse: CollapseStub,
        CollapseItem: CollapseItemStub,
        DataTable: DataTableStub,
        Empty: { props: ['description'], template: '<div>{{ description }}</div>' },
        Grid: SlotStub,
        GridItem: SlotStub,
        Progress: SlotStub,
        RadioButton: RadioButtonStub,
        RadioGroup: RadioGroupStub,
        Select: SlotStub,
        Space: SlotStub,
        Spin: SlotStub,
        Statistic: { props: ['label', 'value'], template: '<div>{{ label }}:{{ value }}</div>' },
        Tag: SlotStub,
        // Tooltip stub：渲染 trigger（含列标题文本）+ default（提示文案）
        Tooltip: { template: '<span><slot name="trigger" /><slot /></span>' },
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

  it('renders overview bucket distribution table when buckets present', async () => {
    vi.mocked(api.getOverview).mockResolvedValueOnce({
      total_turns: 10, avg_reply_seconds: 100, answered_count: 8, timeout_count: 1, timeout_rate: 0.1,
      unanswered_count: 2, customer_count: 5, staff_count: 2,
      buckets: { under_1: 3, '1_5': 2, '5_15': 1, '15_30': 1, over_30: 1, unanswered: 2 },
    })
    const wrapper = mountView()
    await flushPromises()

    expect(wrapper.text()).toContain('回复时长分桶分布')
    expect(wrapper.text()).toContain('<1分钟')
    expect(wrapper.text()).toContain('未回复')
    wrapper.unmount()
  })

  it('renders per-staff reply time bucket matrix (rows=staff, cols=time buckets, values=count)', async () => {
    staffTimeliness.mockResolvedValue({
      exclusive: {
        coverage: { total_event_count: 3, answered_count: 2, miss_count: 1, bot_event_count: 0, unmatched_staff_event_count: 0 },
        departments: [{
          department_id: 1, department_name: '客服部',
          staffs: [{
            staff_id: 1, staff_name: '张三', replied_room_count: 2, message_count: 20, avg_reply_seconds: 120,
            median_reply_seconds: 120, p90_reply_seconds: 150,
            reply_time_buckets: { under_5: 2, '5_10': 0, '10_15': 1, '15_30': 0, over_30: 0 },
            timeout_count: 0, timeout_rate: 0, miss_count: 1,
          }],
        }],
        unassigned_department_staffs: [],
      },
      shared: {
        coverage: { total_event_count: 2, individual_contrib_count: 1, team_miss_count: 1, bot_event_count: 0, unmatched_staff_event_count: 0 },
        team: { first_response_p50_seconds: 60, first_response_p90_seconds: 60, team_miss_count: 1, team_miss_rate: 0.5 },
        individual_contrib: [{
          staff_id: 2, staff_name: '李四', replied_room_count: 1, first_response_count: 1, message_count: 5,
          avg_reply_seconds: 60, median_reply_seconds: 60, p90_reply_seconds: 60,
          reply_time_buckets: { under_5: 1, '5_10': 0, '10_15': 0, '15_30': 0, over_30: 1 },
          timeout_count: 0, timeout_rate: 0,
        }],
      },
      unmatched_responders: [],
    })
    const wrapper = mountView()
    await flushPromises()

    updateExpandedNames!(['overview', 'staff'])
    await flushPromises()

    const text = wrapper.text()
    // 矩阵表标题（独立于宽表）
    expect(text).toContain('绑定员工回复时间细分（独占组）')
    expect(text).toContain('绑定员工回复时间细分（共享组 · 首响归属）')
    // 列头 = 回复时间段
    expect(text).toContain('0-5分')
    expect(text).toContain('5-10分')
    expect(text).toContain('10-15分')
    expect(text).toContain('15-30分')
    expect(text).toContain('30分+')
    expect(text).toContain('合计')
    // 行 = 员工姓名；值 = 次数。矩阵行特征：单元格数 = 部门/员工 + 5 分桶 + 合计（独占 8 列 / 共享 7 列），
    // 且部门列为 '客服部'（独占矩阵）或无部门列但以员工名开头（共享矩阵）
    const rows = wrapper.findAll('tr')
    const zhangRows = rows.filter((r) => r.text().includes('张三'))
    // 张三出现在独占宽表与独占矩阵两处；矩阵行含部门列 '客服部' 且含分桶值序列 2/0/1/0/0/3
    const zhangMatrix = zhangRows.find((r) => r.findAll('td').length === 8)
    expect(zhangMatrix).toBeTruthy()
    const zhangCells = zhangMatrix!.findAll('td').map((td) => td.text())
    expect(zhangCells).toEqual(['客服部', '张三', '2', '0', '1', '0', '0', '3'])
    const liRows = rows.filter((r) => r.text().includes('李四'))
    // 李四出现在共享宽表与共享矩阵；共享矩阵行 7 列（员工 + 5 分桶 + 合计），首列为员工名
    const liMatrix = liRows.find((r) => r.findAll('td').length === 7 && r.findAll('td')[0]?.text() === '李四')
    expect(liMatrix).toBeTruthy()
    const liCells = liMatrix!.findAll('td').map((td) => td.text())
    expect(liCells).toEqual(['李四', '1', '0', '0', '0', '1', '2'])
    wrapper.unmount()
  })

  it('expanding groupReply loads stats and renders four columns', async () => {
    vi.mocked(api.getGroupReplyStats).mockResolvedValueOnce({
      items: [
        { responder_wx_user_id: 'wx-a', staff_name: '张三', replied_room_count: 3, message_count: 42 },
        { responder_wx_user_id: 'wx-b', staff_name: '-', replied_room_count: 1, message_count: 7 },
      ],
    })
    const wrapper = mountView()
    await flushPromises()

    updateExpandedNames!(['overview', 'groupReply'])
    await flushPromises()

    expect(api.getGroupReplyStats).toHaveBeenCalledTimes(1)
    expect(api.getGroupReplyStats).toHaveBeenCalledWith('2026-08-01', 'day')
    const text = wrapper.text()
    expect(text).toContain('员工群回复统计')
    expect(text).toContain('企微id')
    expect(text).toContain('员工名')
    expect(text).toContain('回复量(群)')
    expect(text).toContain('发送消息总数')
    expect(text).toContain('wx-a')
    expect(text).toContain('张三')
    // 历史数据（无部门字段）回退单张总表：不进入分组模式
    expect(text).not.toContain('未分配部门')
    wrapper.unmount()
  })

  it('expanding groupReply renders per-department tables when department present', async () => {
    vi.mocked(api.getGroupReplyStats).mockResolvedValueOnce({
      items: [
        { responder_wx_user_id: 'wx-a', staff_name: '王五', department_id: 201, department_name: '交付服务组', replied_room_count: 9, message_count: 50 },
        { responder_wx_user_id: 'wx-c', staff_name: '-', replied_room_count: 2, message_count: 6 },
        { responder_wx_user_id: 'wx-b', staff_name: '赵六', department_id: 101, department_name: '售后技术支持组', replied_room_count: 5, message_count: 20 },
      ],
    })
    const wrapper = mountView()
    await flushPromises()

    updateExpandedNames!(['overview', 'groupReply'])
    await flushPromises()

    const text = wrapper.text()
    // 部门id升序分表：售后技术支持组(101) → 交付服务组(201)，无部门归末尾「未分配部门」表
    expect(text.indexOf('售后技术支持组')).toBeLessThan(text.indexOf('交付服务组'))
    expect(text.indexOf('交付服务组')).toBeLessThan(text.indexOf('未分配部门'))
    // 各组内行序保持接口返回的回复量(群)降序
    expect(text.indexOf('赵六')).toBeLessThan(text.indexOf('王五'))
    expect(text.indexOf('王五')).toBeLessThan(text.indexOf('wx-c'))
    wrapper.unmount()
  })

  it('share push button pushes link, copies to clipboard and toasts success', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    const { message } = await import('@/plugins/naive-ui')
    const wrapper = mountView()
    await flushPromises()

    // 按钮组只剩分享按钮后，外层 Space stub div 的文本也与按钮一致；取最后一个（最内层按钮）匹配
    const matches = wrapper.findAll('div').filter((d) => d.text() === '分享推送（企微）')
    const btn = matches[matches.length - 1]
    expect(btn).toBeTruthy()
    await btn!.trigger('click')
    await flushPromises()

    expect(api.pushReportShare).toHaveBeenCalledTimes(1)
    expect(api.pushReportShare).toHaveBeenCalledWith('2026-08-01', 'day')
    expect(writeText).toHaveBeenCalledWith('https://cos.example.com/report.html')
    expect(message.success).toHaveBeenCalledWith('分享链接已推送至企微，并复制到剪贴板')
    wrapper.unmount()
  })

  it('no markdown download button in the filter card', async () => {
    const wrapper = mountView()
    await flushPromises()

    expect(wrapper.text()).not.toContain('下载报告')
    expect(wrapper.text()).not.toContain('(.md)')
    wrapper.unmount()
  })

  it('switching to monthly tab queries slot=month and renders stat + timeout sections', async () => {
    vi.mocked(api.getMonthlyReportDates).mockResolvedValue([
      { report_month: '2026-08', report_date: '2026-08-31' },
    ])
    const wrapper = mountView()
    await flushPromises()

    // 顶部 Tab：日报 / 月报
    const tabs = wrapper.findAll('button.radio-btn')
    expect(tabs.length).toBe(2)
    expect(tabs[0].text()).toBe('日报')
    expect(tabs[1].text()).toBe('月报')

    // 切到月报 → 以 (月末日期, 'month') 查询 module-status + overview
    await tabs[1].trigger('click')
    await flushPromises()
    expect(api.getMonthlyReportDates).toHaveBeenCalledTimes(1)
    expect(api.getModuleStatus).toHaveBeenCalledWith('2026-08-31', 'month')
    expect(api.getOverview).toHaveBeenCalledWith('2026-08-31', 'month')

    // 月报渲染纯统计栏目 + 超时会话清单（仅白天时段，第四栏）；LLM 栏目不出现
    const text = wrapper.text()
    expect(text).toContain('一、一览图 KPI')
    expect(text).toContain('二、员工时效分布（独占 / 共享双轨）')
    expect(text).toContain('三、员工群回复统计（全群口径）')
    expect(text).toContain('四、超时会话清单（按超时阈值）')
    expect(text).toContain('仅统计白天(09:00-18:30)时段')
    expect(text).toContain('五、行为数据')
    expect(text).toContain('六、客户咨询量 TOP')
    expect(text).not.toContain('诉求内容分析')
    expect(text).not.toContain('服务效果分析')
    expect(text).not.toContain('产品 / 活动问题')
    wrapper.unmount()
  })

  it('expanding timeout in monthly tab calls monthly endpoint with report_month', async () => {
    vi.mocked(api.getMonthlyReportDates).mockResolvedValue([
      { report_month: '2026-08', report_date: '2026-08-31' },
    ])
    vi.mocked(api.getMonthlyTimeoutConversations).mockResolvedValue({
      items: [
        {
          id: 1, report_date: '2026-08-01', roomid: 'r1', room_name: '观麦1群', customer_wx_user_id: 'c1',
          question_msgid: 'q1', question_msgtime: 1754000000000, question_content: '怎么下单',
          reply_duration_seconds: 960, responder_type: 2, staff_name: '李四', is_timeout: true,
        },
      ],
      page: 1, page_size: 10, total: 1,
    })
    const wrapper = mountView()
    await flushPromises()

    await wrapper.findAll('button.radio-btn')[1].trigger('click')
    await flushPromises()

    // 展开超时会话清单 → 走月度端点（report_month=2026-08），不走日报单日端点
    updateExpandedNames?.(['overview', 'timeout'])
    await flushPromises()
    expect(api.getMonthlyTimeoutConversations).toHaveBeenCalledWith({ report_month: '2026-08', page: 1, page_size: 10 })
    expect(api.getTimeoutConversations).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('观麦1群')
    wrapper.unmount()
  })

  it('monthly tab with no monthly reports shows empty state and keeps daily intact', async () => {
    vi.mocked(api.getMonthlyReportDates).mockResolvedValue([])
    const wrapper = mountView()
    await flushPromises()

    const tabs = wrapper.findAll('button.radio-btn')
    await tabs[1].trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('暂无已生成的月报')
    // 月报空态下不再按 month 查询数据
    expect(api.getModuleStatus).not.toHaveBeenCalledWith('2026-08-31', 'month')

    // 切回日报：恢复日报选中值并重新加载
    api.getModuleStatus.mockClear()
    await wrapper.findAll('button.radio-btn')[0].trigger('click')
    await flushPromises()
    expect(api.getModuleStatus).toHaveBeenCalledWith('2026-08-01', 'day')
    expect(wrapper.text()).toContain('六、诉求内容分析')
    wrapper.unmount()
  })

  it('monthly tab groupReply uses room-day scope header and note', async () => {
    vi.mocked(api.getMonthlyReportDates).mockResolvedValue([
      { report_month: '2026-08', report_date: '2026-08-31' },
    ])
    vi.mocked(api.getGroupReplyStats).mockResolvedValue({
      items: [
        { responder_wx_user_id: 'wx-a', staff_name: '张三', department_id: 10, department_name: '客服部', replied_room_count: 30, message_count: 300 },
      ],
    })
    const wrapper = mountView()
    await flushPromises()

    await wrapper.findAll('button.radio-btn')[1].trigger('click')
    await flushPromises()

    updateExpandedNames!(['overview', 'groupReply'])
    await flushPromises()

    // 月报：回复量列标题为群·日口径，区块带口径注记（消息口径：发送过消息即计入）；日报标题不含 ·日 后缀、无注记
    const text = wrapper.text()
    expect(text).toContain('回复量(群·日)')
    expect(text).toContain('员工在群发送过消息即计入')
    expect(text).toContain('每个自然日每个群记 1 次，整月累加')
    expect(text).toContain('30')
    wrapper.unmount()

    // 日报模式回归：无群·日标题与口径注记
    const daily = mountView()
    await flushPromises()
    expect(daily.text()).not.toContain('回复量(群·日)')
    expect(daily.text()).not.toContain('发送过消息即计入')
    expect(daily.text()).not.toContain('每个自然日每个群记 1 次，整月累加')
    daily.unmount()
  })
})
